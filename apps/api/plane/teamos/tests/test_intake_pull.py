# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""A hook's pulls (intake_pull.py): "Pull now" reads what changed in the source since the last pull, and a pull
from the start reads every record again, which makes what is missing and updates the rest. A source longer than
one pull reads is read a part at a time, to its end."""

from urllib.parse import parse_qs, urlsplit

import psycopg
import pytest
from django.db import connection
from django.utils import timezone

from plane.db.models import Issue, ProjectMember
from plane.teamos import intake_hooks, intake_pull, intake_sources, jobs
from plane.teamos.models import Audit, FieldValue, IntakeHook

from .harbour import client_for
from .test_intake_hooks import ALERT, MAPPING, again, assigned, made, url

SOURCE = "https://alerts.example.com/open?since={$since}"
# The owner is kept in a field too, so someone who cannot be assigned is left out instead of refusing the record.
KEEPS = {**MAPPING, "fields": {**MAPPING["fields"], "workshop_name": "{alert.owner}"}}


@pytest.fixture
def source(monkeypatch):
    """The source's records, and what it was asked. As a source that takes {$since} does, it gives every record
    to a pull that names no time, and nothing to one that does: nothing changed there since."""
    there = {"records": [ALERT, again(ALERT, id="A-18", title="Fan failing on web-2")], "asked": []}

    def fetch_json(method, address, headers, body=None):
        there["asked"].append(address)
        return {"alerts": there["records"] if address.endswith("since=") else []}

    monkeypatch.setattr(intake_sources, "fetch_json", fetch_json)
    return there


def pulling(claims, **changes):
    hook, _ = made(claims, pull={"url": SOURCE, "records_path": "alerts", "every_minutes": 15}, **changes)
    return hook


def pull(claims, hook, who="head", **body):
    return client_for(claims[who]).post(f"{url(claims)}{hook['id']}/pull/", body, format="json")


@pytest.mark.django_db
class TestPullFromTheStart:
    def test_a_pull_reads_only_what_changed_since_the_last(self, claims, source):
        hook = pulling(claims)
        first = pull(claims, hook)
        assert first.status_code == 200, first.json()
        assert first.json()["counts"] == {"created": 2, "updated": 0, "refused": 0, "ignored": 0}
        assert first.json()["error"] is None
        since = IntakeHook.objects.get(id=hook["id"]).pull_state["since"]
        assert since
        second = pull(claims, hook).json()
        assert second["counts"] == {"created": 0, "updated": 0, "refused": 0, "ignored": 0}
        assert source["asked"] == [SOURCE.replace("{$since}", ""), SOURCE.replace("{$since}", since)]

    def test_from_the_start_every_record_is_read_again(self, claims, source):
        hook = pulling(claims)
        assert pull(claims, hook).json()["counts"]["created"] == 2
        Issue.objects.get(external_id="A-18").delete()
        assert pull(claims, hook).json()["counts"]["created"] == 0
        answer = pull(claims, hook, from_start=True)
        assert answer.status_code == 200, answer.json()
        # The deleted one is made again, and the other is found and updated: no second copy.
        assert answer.json()["counts"] == {"created": 1, "updated": 1, "refused": 0, "ignored": 0}
        assert sorted(Issue.objects.values_list("external_id", flat=True)) == ["A-17", "A-18"]
        assert source["asked"][-1] == SOURCE.replace("{$since}", "")
        # The pulls after it read what changed since this one again.
        assert pull(claims, hook).json()["counts"]["updated"] == 0
        assert not source["asked"][-1].endswith("since=")
        said = list(Audit.objects.filter(action="hook_pulled").order_by("created_at").values_list("summary", flat=True))
        assert said[0] == 'Pulled the hook "Monitoring" of the Claims project: 2 created'
        assert said[2] == 'Pulled the hook "Monitoring" of the Claims project from its start: 1 created, 1 updated'

    def test_from_the_start_someone_who_can_be_assigned_by_now_is_assigned(self, claims, source):
        """The records did not change in the source, so the pulls on a schedule never read them again: only a
        pull from the start gives the work items made before to people who joined the project since."""
        source["records"] = [again(ALERT, owner="newcomer@example.com")]
        hook = pulling(claims, mapping=KEEPS)
        assert pull(claims, hook).json()["counts"]["created"] == 1
        item = {"id": Issue.objects.get(external_id="A-17").id}
        assert assigned(item) == []
        assert FieldValue.objects.get(issue_id=item["id"], field__key="workshop_name").value_text == (
            "newcomer@example.com"
        )
        ProjectMember.objects.create(
            project=claims["project"], workspace=claims["ws"], member=claims["newcomer"], role=15
        )
        assert pull(claims, hook).json()["counts"]["updated"] == 0
        assert assigned(item) == []
        assert pull(claims, hook, from_start=True).json()["counts"]["updated"] == 1
        assert assigned(item) == ["newcomer@example.com"]

    def test_from_start_is_true_or_false(self, claims, source):
        hook = pulling(claims)
        answer = pull(claims, hook, from_start="yes")
        assert answer.status_code == 400
        assert answer.json()["error"] == "From the start: true or false."
        assert source["asked"] == []

    def test_only_an_admin_pulls(self, claims, source):
        hook = pulling(claims)
        assert pull(claims, hook, who="handler", from_start=True).status_code == 403
        assert source["asked"] == []


NONE = {"created": 0, "updated": 0, "refused": 0, "ignored": 0}


@pytest.fixture
def long_source(monkeypatch):
    """A source of three records that answers one a page, with the next page's place, read by pulls of two pages
    at most: a pull leaves the third record for the next one. Like `source`, it gives nothing to a pull that
    names a time. With "down" it cannot be read."""
    there = {
        "records": [ALERT, again(ALERT, id="A-18", title="Fan failing on web-2"), again(ALERT, id="A-19")],
        "asked": [],
        "down": False,
    }

    def fetch_json(method, address, headers, body=None):
        there["asked"].append(address)
        if there["down"]:
            raise intake_sources.SourceError("alerts.example.com did not answer: ConnectTimeout.")
        asked = parse_qs(urlsplit(address).query, keep_blank_values=True)
        if asked["since"][0]:
            return {"alerts": [], "next": None}
        page = int(asked.get("page", ["0"])[0])
        return {"alerts": there["records"][page : page + 1], "next": page + 1 if page + 1 < 3 else None}

    monkeypatch.setattr(intake_sources, "fetch_json", fetch_json)
    monkeypatch.setattr(intake_sources, "MAX_PAGES", 2)
    return there


def long_pulling(claims):
    """A hook that pulls the long source every hour."""
    paged = {"url": SOURCE, "records_path": "alerts", "cursor_path": "next", "cursor_param": "page"}
    hook, _ = made(claims, pull={**paged, "every_minutes": 60})
    return hook


def shown(claims, hook):
    return client_for(claims["head"]).get(f"{url(claims)}{hook['id']}/").json()["hook"]


@pytest.mark.django_db
class TestALongSource:
    def test_a_pull_reads_a_part_and_says_there_is_more(self, claims, long_source):
        hook = long_pulling(claims)
        first = pull(claims, hook).json()
        assert (first["counts"], first["pages"], first["more"]) == ({**NONE, "created": 2}, 2, True)
        assert shown(claims, hook)["pull_more"] is True
        second = pull(claims, hook).json()
        assert (second["counts"], second["pages"], second["more"]) == ({**NONE, "created": 1}, 1, False)
        assert shown(claims, hook)["pull_more"] is False
        assert sorted(Issue.objects.values_list("external_id", flat=True)) == ["A-17", "A-18", "A-19"]
        # Read to its end: the pulls after it read what changed since.
        assert pull(claims, hook).json() == {"counts": NONE, "pages": 1, "error": None, "more": False}
        assert parse_qs(urlsplit(long_source["asked"][-1]).query)["since"][0]

    def test_from_the_start_the_next_pulls_go_on_to_the_source_s_end(self, claims, long_source):
        """One request is one pull, so one part: whoever asks pulls again while the answer says more."""
        hook = long_pulling(claims)
        pull(claims, hook)
        assert pull(claims, hook).json()["more"] is False
        first = pull(claims, hook, from_start=True).json()
        assert (first["counts"], first["more"]) == ({**NONE, "updated": 2}, True)
        second = pull(claims, hook).json()
        assert (second["counts"], second["more"]) == ({**NONE, "updated": 1}, False)
        said = list(Audit.objects.filter(action="hook_pulled").order_by("created_at").values_list("summary", flat=True))
        assert said[-2] == (
            'Pulled the hook "Monitoring" of the Claims project from its start: 2 updated; the source has more, '
            "left for the next pull"
        )
        assert said[-1] == 'Pulled the hook "Monitoring" of the Claims project: 1 updated'

    def test_the_job_goes_on_at_its_next_run_whatever_the_hook_s_minutes(self, claims, long_source):
        """Without this a long source pulled every hour took an hour for each part after the first."""
        hook = long_pulling(claims)
        assert pull(claims, hook).json()["more"] is True
        row = IntakeHook.objects.get(id=hook["id"])
        assert intake_pull.due(row, timezone.now())
        assert intake_pull.pull_due(claims["ws"], None) == {"Monitoring": {**NONE, "created": 1}}
        row.refresh_from_db()
        # Read to its end: due every hour again.
        assert not intake_pull.due(row, timezone.now())
        assert intake_pull.pull_due(claims["ws"], None) == {}
        assert len(long_source["asked"]) == 3

    def test_a_source_that_cannot_be_read_waits_for_its_minutes(self, claims, long_source):
        hook = long_pulling(claims)
        assert pull(claims, hook).json()["more"] is True
        long_source["down"] = True
        stopped = pull(claims, hook).json()
        assert stopped["error"] == "alerts.example.com did not answer: ConnectTimeout."
        assert stopped["more"] is False
        row = IntakeHook.objects.get(id=hook["id"])
        assert not intake_pull.due(row, timezone.now())
        assert intake_pull.pull_due(claims["ws"], None) == {}
        # It kept its place: once the source answers, the pull goes on from there.
        long_source["down"] = False
        assert pull(claims, hook).json()["counts"] == {**NONE, "created": 1}

    def test_a_pull_goes_on_from_where_another_stopped(self, claims, long_source):
        """A pull that waited for another reads the hook's place again, not the one it knew before."""
        hook = long_pulling(claims)
        before = IntakeHook.objects.get(id=hook["id"])
        assert pull(claims, hook).json()["more"] is True
        with intake_pull.holding(before) as held:
            assert held is True
            result = intake_pull.pull_hook(before)
        assert (result["counts"], result["more"]) == ({**NONE, "created": 1}, False)
        assert len(long_source["asked"]) == 3

    def test_the_job_leaves_a_hook_that_is_being_pulled(self, claims, long_source):
        """The other pull is another connection's: a test's own pulls share one transaction, so one lock."""
        hook = long_pulling(claims)  # never pulled yet, so due
        other = psycopg.connect(**connection.get_connection_params())
        try:
            other.execute("SELECT pg_advisory_lock(%s, hashtext(%s))", (intake_pull.PULL_LOCK, hook["id"]))
            assert intake_pull.pull_due(claims["ws"], None) == {}
            assert long_source["asked"] == []
            other.execute("SELECT pg_advisory_unlock(%s, hashtext(%s))", (intake_pull.PULL_LOCK, hook["id"]))
            assert intake_pull.pull_due(claims["ws"], None) == {"Monitoring": {**NONE, "created": 2}}
        finally:
            other.close()


@pytest.fixture
def depths(long_source, monkeypatch):
    """How many transactions of the pull's own were open each time the source was asked. A test runs in one
    transaction already, so one opened inside it shows as a savepoint."""
    seen, asked = [], intake_sources.fetch_json

    def fetch_json(method, address, headers, body=None):
        seen.append(len(connection.savepoint_ids))
        return asked(method, address, headers, body)

    monkeypatch.setattr(intake_sources, "fetch_json", fetch_json)
    return seen


@pytest.mark.django_db
class TestAPullHoldsNoLockWhileItFetches:
    """Making a work item takes its project's lock until the transaction ends (Issue.save): a source asked
    inside that transaction kept everyone from making a work item in the project until it had answered."""

    def test_a_request_asks_the_source_with_no_transaction_open(self, claims, depths):
        hook = long_pulling(claims)
        assert pull(claims, hook).json()["pages"] == 2
        assert depths == [0, 0]

    def test_the_job_asks_the_source_with_no_transaction_open(self, claims, depths):
        long_pulling(claims)
        results = jobs.run_for(claims["ws"], names=["pull intake hooks"])
        assert results == {"pull intake hooks": {"Monitoring": {**NONE, "created": 2}}}
        assert depths == [0, 0]

    def test_a_page_that_fails_leaves_the_pages_before_it(self, claims, long_source, monkeypatch):
        """The second page's records cannot be applied: the first page's work item stays, with the place after
        it, so the next pull reads the second page again and not the first."""
        hook = long_pulling(claims)
        apply, calls = intake_hooks.apply_records, []

        def failing(*args, **kwargs):
            calls.append(1)
            if len(calls) == 2:
                raise RuntimeError("the second page cannot be applied")
            return apply(*args, **kwargs)

        monkeypatch.setattr(intake_hooks, "apply_records", failing)
        row = IntakeHook.objects.get(id=hook["id"])
        with pytest.raises(RuntimeError), intake_pull.holding(row):
            intake_pull.pull_hook(row)
        assert list(Issue.objects.values_list("external_id", flat=True)) == ["A-17"]
        row.refresh_from_db()
        assert row.pull_state["cursor"] == "1"
        assert row.pulled_at is None  # not a finished pull: it is still due
        second = pull(claims, hook).json()
        assert (second["counts"], second["more"]) == ({**NONE, "created": 2}, False)
        assert sorted(Issue.objects.values_list("external_id", flat=True)) == ["A-17", "A-18", "A-19"]
