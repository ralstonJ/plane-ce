# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""The Linear import from a project's settings: into a project that is there (linear_import.py), its runs, their
key and who may start them, and untying the project from its team (linear_runs.py)."""

import copy
import datetime

import pytest
from django.utils import timezone

from plane.teamos import linear_runs
from plane.teamos.linear import Linear, LinearError
from plane.teamos.linear_import import Import
from plane.teamos.models import Audit, LinearRun
from plane.teamos.plane import Cycle, Issue, Module, Project, State

from .conftest import make_project
from .harbour import client_for
from .test_linear_import import an_issue, document  # noqa: F401 (document is a fixture)

KEY = "lin_api_not_a_real_key"
TEAM = {"id": "t1", "key": "ENG", "name": "Engineering"}


def into(claims, doc, **options):
    return Import(claims["ws"], claims["head"], copy.deepcopy(doc), project=claims["project"], **options).run()


class TestIntoAProject:
    def test_it_comes_into_the_project_which_keeps_its_name(self, claims, document):  # noqa: F811
        done = into(claims, document)
        project = Project.objects.get(pk=claims["project"].pk)
        assert Project.objects.count() == 1 and "project" not in done.made
        assert (project.name, project.identifier) == ("Claims", "CLM")
        assert (project.external_source, project.external_id) == ("linear", "t1")
        assert (project.cycle_view, project.module_view, project.page_view) == (True, True, True)
        assert Issue.objects.filter(project=project).count() == len(document["issues"])
        assert Cycle.objects.get().project == project and Module.objects.get().project == project
        assert any("Linear's ENG-1 is CLM-1 here" in note for note in done.notes)
        assert Audit.objects.filter(action="linear_imported", entity_id=project.id).count() == 1

    def test_a_state_it_has_is_used_and_it_keeps_one_default(self, claims, document):  # noqa: F811
        claims["todo"].default = True
        claims["todo"].save()
        into(claims, document)
        states = State.objects.filter(project=claims["project"])
        assert states.filter(name="Todo").count() == 1
        assert list(states.filter(default=True)) == [claims["todo"]]
        assert states.filter(name="Done", external_source="linear").exists()

    def test_what_the_team_lacks_is_not_turned_on(self, claims, document):  # noqa: F811
        Project.objects.filter(pk=claims["project"].pk).update(cycle_view=False, module_view=False)
        claims["project"].refresh_from_db()
        document["cycles"], document["projects"], document["milestones"], document["updates"] = [], [], [], []
        for issue in document["issues"]:
            issue.update(cycle=None, project=None, projectMilestone=None)
        into(claims, document)
        project = Project.objects.get(pk=claims["project"].pk)
        assert (project.cycle_view, project.module_view) == (False, False)

    def test_a_number_taken_here(self, claims, document):  # noqa: F811
        made = Issue.objects.create(name="Made here", project=claims["project"], workspace=claims["ws"])
        document["issues"].append(an_issue(made.sequence_id))
        done = into(claims, document)
        there = Issue.objects.get(external_id=f"i{made.sequence_id}")
        assert there.sequence_id != made.sequence_id
        assert any(f"ENG-{made.sequence_id} is CLM-{there.sequence_id} here" in note for note in done.notes)
        # It took a number after Linear's last, so every other issue kept its own.
        assert there.sequence_id > max(int(row["number"]) for row in document["issues"])
        assert len(done.renumbered) == 1
        kept = Issue.objects.filter(external_source="linear").exclude(pk=there.pk)
        assert all(issue.sequence_id == int(issue.external_id[1:]) for issue in kept)
        after = Issue.objects.create(name="Made after", project=claims["project"], workspace=claims["ws"])
        assert after.sequence_id == there.sequence_id + 1

    def test_many_numbers_taken_are_one_note(self, claims, document):  # noqa: F811
        document["issues"] = []
        for _ in range(11):
            made = Issue.objects.create(name="Made here", project=claims["project"], workspace=claims["ws"])
            document["issues"].append(an_issue(made.sequence_id))
        done = into(claims, document)
        notes = [note for note in done.notes if "another number here" in note]
        assert len(notes) == 1 and notes[0].startswith("11 work items") and "and 1 more" in notes[0]

    def test_again_finds_what_it_made(self, claims, document):  # noqa: F811
        into(claims, document)
        again = into(claims, document)
        assert not again.made and not again.changed

    def test_another_team_is_refused(self, claims, document):  # noqa: F811
        into(claims, document)
        document["team"] = {**document["team"], "id": "t2", "name": "Ops"}
        with pytest.raises(LinearError, match="holds another import already"):
            into(claims, document)

    def test_a_team_imported_elsewhere_is_refused(self, claims, document):  # noqa: F811
        into(claims, document)
        other = make_project(claims)
        with pytest.raises(LinearError, match="imported into the project Claims already"):
            Import(claims["ws"], claims["admin"], copy.deepcopy(document), project=other).run()


@pytest.fixture
def api(claims, document, monkeypatch):  # noqa: F811
    """Linear, as the endpoints see it: one team the key reads, and the document as what is read of it."""
    seen = {"keys": [], "queued": []}

    def ask(self, query, variables):
        seen["keys"].append(self.headers["Authorization"])
        return {"team": TEAM if variables["id"] == "t1" else None}

    def pages(self, field, query, variables):
        seen["keys"].append(self.headers["Authorization"])
        return [TEAM, {"id": "t2", "key": "OPS", "name": "Operations"}]

    def read(linear, key=None, said=None):
        seen["keys"].append(linear.headers["Authorization"])
        return copy.deepcopy(document)

    monkeypatch.setattr(Linear, "ask", ask)
    monkeypatch.setattr(Linear, "pages", pages)
    monkeypatch.setattr(linear_runs, "read_team", read)
    monkeypatch.setattr(linear_runs, "queue", lambda run_id: seen["queued"].append(run_id))
    seen["url"] = f"/api/teamos/workspaces/harbour/projects/{claims['project'].id}/linear/"
    seen["head"] = client_for(claims["head"])
    return seen


def started(api, capture, **body):
    with capture(execute=True):
        answer = api["head"].post(api["url"], {"key": KEY, "team_id": "t1", **body}, format="json")
    return answer


class TestRuns:
    def test_only_an_admin_of_the_project(self, claims, api):
        for name in ("handler", "hr"):
            client = client_for(claims[name])
            assert client.get(api["url"]).status_code == 403
            assert client.post(api["url"], {"key": KEY, "team_id": "t1"}, format="json").status_code == 403
            assert client.post(api["url"] + "teams/", {"key": KEY}, format="json").status_code == 403
        assert "imports into it from Linear" in client_for(claims["handler"]).get(api["url"]).json()["error"]
        assert client_for(claims["admin"]).get(api["url"]).status_code == 200
        assert not api["keys"]

    def test_the_page_before_anything(self, claims, api):
        answer = api["head"].get(api["url"]).json()
        assert answer["project"]["identifier"] == "CLM"
        assert (answer["team"], answer["active"], answer["runs"], answer["other_import"]) == (None, None, [], False)

    def test_the_teams_a_key_reads(self, api):
        answer = api["head"].post(api["url"] + "teams/", {"key": f" {KEY} "}, format="json")
        assert [team["key"] for team in answer.json()["teams"]] == ["ENG", "OPS"]
        assert api["keys"] == [KEY] and not LinearRun.objects.exists()
        assert api["head"].post(api["url"] + "teams/", {"key": " "}, format="json").json()["fields"]["key"]

    def test_linears_reason_is_said(self, api, monkeypatch):
        def refuse(self, field, query, variables):
            raise LinearError("Linear could not be read: it answered 401")

        monkeypatch.setattr(Linear, "pages", refuse)
        answer = api["head"].post(api["url"] + "teams/", {"key": KEY}, format="json")
        assert (answer.status_code, answer.json()["code"]) == (400, "linear")
        assert answer.json()["error"] == "Linear could not be read: it answered 401"

    def test_an_import(self, claims, api, django_capture_on_commit_callbacks):
        answer = started(api, django_capture_on_commit_callbacks)
        assert answer.status_code == 202 and answer.json()["run"]["status"] == "queued"
        run = LinearRun.objects.get()
        assert api["queued"] == [run.id]
        # The key is kept encrypted, and is in no answer.
        assert run.key and KEY not in run.key and KEY not in answer.content.decode()
        assert api["head"].get(api["url"]).json()["active"]["id"] == str(run.id)
        assert KEY not in api["head"].get(api["url"]).content.decode()

        assert linear_runs.work(run.id) == "done"
        run.refresh_from_db()
        assert (run.status, run.key, run.error) == ("done", None, None)
        assert run.result["added"]["work items"] == run.result["read"]["issues"] > 0
        assert Issue.objects.filter(project=claims["project"]).count() == run.result["read"]["issues"]
        page = api["head"].get(api["url"]).json()
        assert page["active"] is None and page["team"] == TEAM
        assert page["runs"][0]["started_by"] and page["runs"][0]["result"]["added"]["cycles"] == 1
        assert linear_runs.work(run.id) == "not waiting"

    def test_a_preview_keeps_nothing(self, claims, api, django_capture_on_commit_callbacks):
        started(api, django_capture_on_commit_callbacks, preview=True)
        run = LinearRun.objects.get()
        assert linear_runs.work(run.id) == "done"
        run.refresh_from_db()
        assert (run.status, run.preview, run.key) == ("done", True, None)
        assert run.result["added"]["work items"] > 0
        assert not any(note.startswith('The file "') for note in run.result["notes"])
        assert not Issue.objects.filter(project=claims["project"]).exists()
        assert not Cycle.objects.exists() and not Audit.objects.filter(action="linear_imported").exists()
        project = Project.objects.get(pk=claims["project"].pk)
        assert project.external_source is None and api["head"].get(api["url"]).json()["team"] is None

    def test_one_at_a_time(self, api, django_capture_on_commit_callbacks):
        started(api, django_capture_on_commit_callbacks)
        again = started(api, django_capture_on_commit_callbacks)
        assert (again.status_code, again.json()["code"]) == (409, "running")
        assert LinearRun.objects.count() == 1

    def test_what_is_wrong_is_said_before_it_is_queued(self, claims, api, django_capture_on_commit_callbacks):
        answer = api["head"].post(api["url"], {"key": KEY, "team_id": "nope"}, format="json")
        assert answer.status_code == 400 and "no such Linear team" in answer.json()["fields"]["team_id"]
        assert api["head"].post(api["url"], {"team_id": "t1"}, format="json").json()["fields"]["key"]
        Project.objects.filter(pk=claims["project"].pk).update(external_source="linear", external_id="t9")
        answer = started(api, django_capture_on_commit_callbacks)
        assert answer.status_code == 409 and "holds another import already" in answer.json()["error"]
        assert not LinearRun.objects.exists() and not api["queued"]

    def test_a_failure_is_kept_with_its_reason_and_the_key_goes(
        self, claims, api, monkeypatch, django_capture_on_commit_callbacks
    ):
        def fail(linear, key=None, said=None):
            raise LinearError("Linear refused the request: Query too complex")

        monkeypatch.setattr(linear_runs, "read_team", fail)
        started(api, django_capture_on_commit_callbacks)
        run = LinearRun.objects.get()
        assert linear_runs.work(run.id) == "failed"
        run.refresh_from_db()
        assert (run.status, run.key) == ("failed", None)
        assert run.error == "Linear refused the request: Query too complex"
        assert api["head"].get(api["url"]).json()["runs"][0]["error"] == run.error
        # Another may start at once.
        assert started(api, django_capture_on_commit_callbacks).status_code == 202

    def test_a_failure_while_writing_keeps_nothing(self, claims, api, monkeypatch, django_capture_on_commit_callbacks):
        def fail(self):
            raise RuntimeError("boom")

        monkeypatch.setattr(Import, "comments", fail)
        started(api, django_capture_on_commit_callbacks)
        run = LinearRun.objects.get()
        assert linear_runs.work(run.id) == "failed"
        run.refresh_from_db()
        assert run.status == "failed" and run.key is None and run.error
        assert not Issue.objects.filter(project=claims["project"]).exists()

    def test_a_queue_that_cannot_be_reached(self, api, monkeypatch, django_capture_on_commit_callbacks):
        from plane.teamos import tasks

        def down(*args, **kwargs):
            raise ConnectionError("no broker")

        monkeypatch.undo()
        monkeypatch.setattr(Linear, "ask", lambda self, query, variables: {"team": TEAM})
        monkeypatch.setattr(tasks.import_linear, "delay", down)
        started(api, django_capture_on_commit_callbacks)
        run = LinearRun.objects.get()
        assert (run.status, run.key) == ("failed", None) and "worker queue cannot be reached" in run.error

    def test_a_run_that_never_ended_is_failed(self, claims, api, django_capture_on_commit_callbacks):
        started(api, django_capture_on_commit_callbacks)
        long_ago = timezone.now() - linear_runs.STALE - datetime.timedelta(minutes=1)
        LinearRun.objects.update(created_at=long_ago, status="running")
        assert linear_runs.expire_all(claims["ws"], None) == 1
        run = LinearRun.objects.get()
        assert (run.status, run.key, run.error) == ("failed", None, linear_runs.STOPPED)

    def test_the_runs_kept(self, claims, api, monkeypatch, django_capture_on_commit_callbacks):
        monkeypatch.setattr(linear_runs, "KEPT", 2)
        for _ in range(3):
            started(api, django_capture_on_commit_callbacks, preview=True)
            linear_runs.work(LinearRun.objects.get(status="queued").id)
        assert LinearRun.objects.count() == 2


class TestUntie:
    def imported(self, api, capture):
        started(api, capture)
        assert linear_runs.work(LinearRun.objects.get(status="queued").id) == "done"

    def test_the_tie_goes_and_what_the_import_made_stays(
        self,
        claims,
        api,
        document,  # noqa: F811
        django_capture_on_commit_callbacks,
    ):
        self.imported(api, django_capture_on_commit_callbacks)
        answer = api["head"].post(api["url"] + "untie/")
        assert answer.status_code == 200
        assert answer.json() == {
            "untied": TEAM,
            "message": "Untied the Claims project from the Linear team Engineering (ENG).",
        }
        project = Project.objects.get(pk=claims["project"].pk)
        assert (project.external_source, project.external_id) == (None, None)
        assert Issue.objects.filter(project=project, external_source="linear").count() == len(document["issues"])
        assert Cycle.objects.filter(project=project).count() == 1
        page = api["head"].get(api["url"]).json()
        assert page["team"] is None and len(page["runs"]) == 1
        row = Audit.objects.get(action="linear_untied")
        assert (row.area, row.entity_id, row.actor_user) == ("project", project.id, claims["head"])
        assert row.summary == "Untied the Claims project from the Linear team Engineering (ENG)"
        assert row.before == {"external_source": "linear", "external_id": "t1"}

    def test_then_the_team_comes_into_another_project(
        self,
        claims,
        api,
        document,  # noqa: F811
        django_capture_on_commit_callbacks,
    ):
        self.imported(api, django_capture_on_commit_callbacks)
        other = make_project(claims)
        with pytest.raises(LinearError, match="or untie Claims from the team first"):
            Import(claims["ws"], claims["admin"], copy.deepcopy(document), project=other).run()
        assert api["head"].post(api["url"] + "untie/").status_code == 200
        done = Import(claims["ws"], claims["admin"], copy.deepcopy(document), project=other).run()
        # A copy of its own: what the first import made is still in Claims, untouched.
        assert done.made["work items"] == len(document["issues"])
        assert Issue.objects.filter(project=other).count() == len(document["issues"])
        assert Issue.objects.filter(project=claims["project"]).count() == len(document["issues"])
        assert Project.objects.get(pk=other.pk).external_id == "t1"
        assert Project.objects.get(pk=claims["project"].pk).external_source is None

    def test_the_same_team_again_ties_it_again_and_finds_what_is_here(
        self,
        claims,
        api,
        document,  # noqa: F811
        django_capture_on_commit_callbacks,
    ):
        self.imported(api, django_capture_on_commit_callbacks)
        api["head"].post(api["url"] + "untie/")
        claims["project"].refresh_from_db()
        again = into(claims, document)
        assert not again.made and not again.changed
        project = Project.objects.get(pk=claims["project"].pk)
        assert (project.external_source, project.external_id) == ("linear", "t1")

    def test_another_team_comes_into_the_untied_project(
        self,
        claims,
        api,
        document,  # noqa: F811
        django_capture_on_commit_callbacks,
    ):
        self.imported(api, django_capture_on_commit_callbacks)
        claims["project"].refresh_from_db()  # the run tied another copy of the row
        document["team"] = {**document["team"], "id": "t2", "name": "Ops"}
        with pytest.raises(LinearError, match="holds another import already"):
            into(claims, document)
        api["head"].post(api["url"] + "untie/")
        claims["project"].refresh_from_db()
        document["issues"], document["comments"] = [], []
        into(claims, document)
        assert Project.objects.get(pk=claims["project"].pk).external_id == "t2"

    def test_only_an_admin_of_the_project(self, claims, api, django_capture_on_commit_callbacks):
        self.imported(api, django_capture_on_commit_callbacks)
        for name in ("handler", "hr"):
            answer = client_for(claims[name]).post(api["url"] + "untie/")
            assert answer.status_code == 403 and "imports into it from Linear" in answer.json()["error"]
        assert Project.objects.get(pk=claims["project"].pk).external_source == "linear"
        assert client_for(claims["admin"]).post(api["url"] + "untie/").status_code == 200

    def test_a_project_that_is_not_tied(self, claims, api):
        answer = api["head"].post(api["url"] + "untie/")
        assert (answer.status_code, answer.json()["code"]) == (409, "not_tied")
        assert answer.json()["error"] == "The Claims project is not tied to a Linear team."
        # An import from another system is not Linear's tie to take away.
        Project.objects.filter(pk=claims["project"].pk).update(external_source="jira", external_id="J1")
        assert api["head"].post(api["url"] + "untie/").json()["code"] == "not_tied"
        assert Project.objects.get(pk=claims["project"].pk).external_source == "jira"
        assert not Audit.objects.filter(action="linear_untied").exists()

    def test_not_while_a_run_waits_or_works(self, claims, api, django_capture_on_commit_callbacks):
        self.imported(api, django_capture_on_commit_callbacks)
        started(api, django_capture_on_commit_callbacks)
        answer = api["head"].post(api["url"] + "untie/")
        assert (answer.status_code, answer.json()["code"]) == (409, "running")
        assert "wait for it to end, then untie it" in answer.json()["error"]
        assert Project.objects.get(pk=claims["project"].pk).external_source == "linear"
        # A run that never ended is failed first, so it does not hold the project for ever.
        LinearRun.objects.filter(status="queued").update(
            created_at=timezone.now() - linear_runs.STALE - datetime.timedelta(minutes=1)
        )
        assert api["head"].post(api["url"] + "untie/").status_code == 200

    def test_a_team_the_command_brought_has_no_name_here(self, claims, api):
        Project.objects.filter(pk=claims["project"].pk).update(external_source="linear", external_id="t9")
        answer = api["head"].post(api["url"] + "untie/")
        assert answer.json() == {
            "untied": {"id": "t9", "key": "", "name": ""},
            "message": "Untied the Claims project from its Linear team.",
        }
