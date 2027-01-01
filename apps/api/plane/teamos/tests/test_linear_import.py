# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""The Linear import: what is read (linear.py), what it becomes here (linear_import.py), and the command."""

import copy
import datetime
import json

import pytest
from django.core.management import CommandError, call_command

from plane.teamos import linear, linear_import
from plane.teamos.linear import Linear, LinearError, read_team, to_html
from plane.teamos.linear_import import Import
from plane.teamos.models import Audit
from plane.teamos.plane import (
    Cycle,
    CycleIssue,
    FileAsset,
    Issue,
    IssueActivity,
    IssueAssignee,
    IssueComment,
    IssueLink,
    IssueRelation,
    Label,
    Module,
    ModuleIssue,
    Page,
    Project,
    ProjectMember,
    State,
)

IMAGE = "https://uploads.linear.app/a/b/roof.png"


def an_issue(number, **values):
    return {
        "id": f"i{number}",
        "number": number,
        "identifier": f"ENG-{number}",
        "title": f"Issue {number}",
        "description": None,
        "priority": 0,
        "estimate": None,
        "dueDate": None,
        "createdAt": "2026-01-05T08:00:00.000Z",
        "updatedAt": "2026-01-06T08:00:00.000Z",
        "completedAt": None,
        "archivedAt": None,
        "url": f"https://linear.app/acme/issue/ENG-{number}",
        "labelIds": [],
        "state": {"id": "s-todo"},
        "assignee": None,
        "creator": {"id": "u-head"},
        "parent": None,
        "cycle": None,
        "project": None,
        "projectMilestone": None,
        **values,
    }


def a_comment(linear_id, issue, body, **values):
    return {
        "id": linear_id,
        "body": body,
        "createdAt": "2026-01-07T08:00:00.000Z",
        "updatedAt": "2026-01-07T08:00:00.000Z",
        "editedAt": None,
        "issue": {"id": issue},
        "parent": None,
        "user": {"id": "u-head"},
        "externalUser": None,
        "botActor": None,
        **values,
    }


@pytest.fixture
def document():
    return {
        "read_at": "2026-02-01T00:00:00+00:00",
        "team": {
            "id": "t1",
            "key": "ENG",
            "name": "Engineering",
            "description": "Builds things",
            "timezone": "Asia/Shanghai",
            "visibility": "public",
            "defaultIssueState": {"id": "s-todo"},
        },
        "states": [
            {"id": "s-done", "name": "Done", "description": None, "color": "#0f0", "type": "completed", "position": 3},
            {"id": "s-todo", "name": "Todo", "description": None, "color": "#ccc", "type": "unstarted", "position": 1},
            {"id": "s-tri", "name": "Triage", "description": None, "color": "#ccc", "type": "triage", "position": 0},
        ],
        "labels": [
            {"id": "l-type", "name": "Type", "description": None, "color": "#111", "isGroup": True, "parent": None},
            {
                "id": "l-bug",
                "name": "Bug",
                "description": None,
                "color": "#f00",
                "isGroup": False,
                "parent": {"id": "l-type"},
            },
            {"id": "l-unused", "name": "Unused", "description": None, "color": "", "isGroup": False, "parent": None},
        ],
        "users": [
            {"id": "u-head", "name": "Lena", "displayName": "lena", "email": "HEAD@example.com"},
            {"id": "u-gone", "name": "gone@example.com", "displayName": "gone", "email": "gone@example.com"},
        ],
        "cycles": [
            {
                "id": "c1",
                "number": 1,
                "name": None,
                "description": None,
                "startsAt": "2026-01-04T16:00:00.000Z",
                "endsAt": "2026-01-11T16:00:00.000Z",
            }
        ],
        "projects": [
            {
                "id": "p1",
                "name": "Portal",
                "description": "The portal",
                "content": "More of it",
                "startDate": "2026-01-01",
                "targetDate": None,
                "createdAt": "2026-01-01T08:00:00.000Z",
                "updatedAt": "2026-01-01T08:00:00.000Z",
                "url": "https://linear.app/acme/project/portal",
                "status": {"type": "started"},
                "lead": {"id": "u-head"},
                "members": {"nodes": [{"id": "u-head"}, {"id": "u-gone"}]},
                "externalLinks": {"nodes": [{"id": "e1", "label": "Plan", "url": "https://example.com/plan"}]},
            }
        ],
        "milestones": [
            {
                "id": "m1",
                "name": "Phase 1",
                "description": None,
                "targetDate": "2026-03-01",
                "sortOrder": 1,
                "project": {"id": "p1"},
            }
        ],
        "issues": [
            an_issue(7, state={"id": "s-done"}, parent={"id": "i9"}, completedAt="2026-01-06T07:00:00.000Z"),
            an_issue(
                9,
                title="Fix the roof",
                description=f"See **this**\n\n![roof]({IMAGE})",
                priority=2,
                estimate=3,
                dueDate="2026-01-20",
                labelIds=["l-bug"],
                assignee={"id": "u-head"},
                cycle={"id": "c1"},
                project={"id": "p1"},
                projectMilestone={"id": "m1"},
            ),
            an_issue(12, assignee={"id": "u-gone"}, creator={"id": "u-gone"}),
        ],
        "comments": [
            a_comment("k2", "i9", "A reply", parent={"id": "k1"}, createdAt="2026-01-08T08:00:00.000Z"),
            a_comment("k1", "i9", "From <someone> gone", user={"id": "u-gone"}),
        ],
        "attachments": [
            {"id": "a1", "title": "PR 5", "subtitle": None, "url": "https://example.com/pr/5", "issue": {"id": "i9"}}
        ],
        "relations": [{"id": "r1", "type": "blocks", "issue": {"id": "i7"}, "relatedIssue": {"id": "i9"}}],
        "moves": [],
        "documents": [
            {
                "id": "d1",
                "title": "Reply",
                "content": "# Hello",
                "createdAt": "2026-01-02T08:00:00.000Z",
                "updatedAt": "2026-01-02T08:00:00.000Z",
                "creator": {"id": "u-head"},
                "project": {"id": "p1", "name": "Portal"},
                "issue": None,
            }
        ],
        "updates": [
            {
                "id": "up1",
                "body": "Going well",
                "health": "onTrack",
                "createdAt": "2026-01-03T08:00:00.000Z",
                "updatedAt": "2026-01-03T08:00:00.000Z",
                "user": {"id": "u-head"},
                "project": {"id": "p1"},
            }
        ],
    }


def run(company, document, **options):
    return Import(company["ws"], company["admin"], copy.deepcopy(document), **options).run()


def item(number):
    return Issue.all_objects.get(external_source="linear", external_id=f"i{number}")


class TestMarkdown:
    def test_text_lists_tables_and_no_raw_html(self):
        html = to_html("~~old~~ <script>x</script>\n\n| a | b |\n|---|---|\n| 1 | 2 |")
        assert "<s>old</s>" in html and "<td>1</td>" in html and "<script" not in html

    def test_tasks(self):
        html = to_html("- [x] done\n- [ ] not yet\n  - plain")
        assert html.count('data-type="taskItem"') == 2
        assert 'data-checked="true"' in html and 'data-checked="false"' in html and "[x]" not in html
        assert html.count('data-type="taskList"') == 1

    def test_nothing(self):
        assert to_html(None) == to_html("  ") == "<p></p>"

    def test_an_uploaded_image_kept_or_left_as_a_link(self):
        assert to_html(f"![roof]({IMAGE})", lambda *_: "abc").startswith("<image-component")
        left = to_html(f"![roof]({IMAGE})")
        assert f'href="{IMAGE}"' in left and ">roof</a>" in left

    def test_a_section(self):
        assert "+++" not in to_html("+++ More\ninside\n+++") and "<strong>More</strong>" in to_html("+++ More\nx\n+++")


@pytest.mark.django_db
class TestImport:
    def test_the_project_and_what_is_in_it(self, company, document):
        done = run(company, document)
        project = Project.objects.get(external_source="linear", external_id="t1")
        assert (project.identifier, project.name, project.cycle_view, project.module_view) == (
            "ENG",
            "Engineering",
            True,
            True,
        )
        # The unused triage state does not come; the default is Linear's.
        assert list(State.objects.filter(project=project).values_list("name", "group", "default")) == [
            ("Todo", "unstarted", True),
            ("Done", "completed", False),
        ]
        assert set(Label.objects.filter(project=project).values_list("name", "parent__name")) == {
            ("Type", None),
            ("Bug", "Type"),
            ("Phase 1", None),
        }
        assert ProjectMember.objects.get(project=project, member=company["head"]).role == 15
        assert ProjectMember.objects.get(project=project, member=company["admin"]).role == 20
        assert done.made["work items"] == 3
        row = Audit.objects.get(action="linear_imported")
        assert row.actor_user == company["admin"] and row.after["added"]["work items"] == 3

    def test_a_work_item(self, company, document):
        run(company, document)
        issue = item(9)
        assert (issue.sequence_id, issue.name, issue.priority) == (9, "Fix the roof", "high")
        assert issue.target_date == datetime.date(2026, 1, 20)
        assert issue.estimate_point.value == "3"
        assert issue.created_by == company["head"]
        assert issue.created_at.isoformat() == "2026-01-05T08:00:00+00:00"
        assert "<strong>this</strong>" in issue.description_html and "this" in issue.description_stripped
        assert IssueAssignee.objects.get(issue=issue).assignee == company["head"]
        assert CycleIssue.objects.get(issue=issue).cycle.name == "Cycle 1"
        assert ModuleIssue.objects.get(issue=issue).module.name == "Portal"
        assert set(IssueLink.objects.filter(issue=issue).values_list("title", flat=True)) == {"PR 5", "ENG-9 in Linear"}
        created = IssueActivity.objects.get(issue=issue, field=None)
        assert created.verb == "created" and created.actor == company["head"]

        done = item(7)
        assert done.parent == issue and done.state.name == "Done"
        assert done.completed_at.isoformat() == "2026-01-06T07:00:00+00:00"
        # i7 blocks i9: here, i9 is blocked by i7.
        relation = IssueRelation.objects.get()
        assert (relation.issue, relation.related_issue, relation.relation_type) == (issue, done, "blocked_by")

    def test_the_next_work_item_made_here_follows_linears_numbers(self, company, document):
        project = run(company, document).project
        assert Issue.objects.create(name="New", project=project, workspace=company["ws"]).sequence_id == 13

    def test_a_cycle_keeps_its_days_in_the_projects_time_zone(self, company, document):
        company["ws"].timezone = "Asia/Dubai"
        company["ws"].save()
        run(company, document)
        cycle = Cycle.objects.get()
        # Midnight to midnight in Shanghai, 5 to 11 January; the same days in Dubai (UTC+4).
        assert cycle.start_date.isoformat() == "2026-01-04T20:00:01+00:00"
        assert cycle.end_date.isoformat() == "2026-01-11T19:59:00+00:00"

    def test_an_issue_made_in_its_cycle_joined_when_linear_says(self, company, document):
        document["issues"][1]["addedToCycleAt"] = "2026-01-06T09:00:00.000Z"
        done = run(company, document)
        joined = IssueActivity.objects.get(field="cycles")
        assert (joined.issue, joined.verb, joined.comment) == (item(9), "created", "added cycle Cycle 1")
        assert joined.new_identifier == Cycle.objects.get().id and joined.actor == company["head"]
        assert (
            joined.created_at.isoformat()
            == "2026-01-06T09:00:00+00:00"
            == CycleIssue.objects.get().created_at.isoformat()
        )
        assert done.made["cycle changes"] == 1

    def test_an_issue_with_no_date_for_its_cycle_joined_when_it_was_made(self, company, document):
        run(company, document)
        assert IssueActivity.objects.get(field="cycles").created_at.isoformat() == "2026-01-05T08:00:00+00:00"

    def test_an_issues_changes_of_cycle_are_its_activity(self, company, document):
        document["cycles"].append({**document["cycles"][0], "id": "c2", "number": 2, "name": "Second"})
        document["issues"][1]["cycle"] = {"id": "c2"}

        def move(at, old, new, issue="i9"):
            return {
                "id": at,
                "issue": issue,
                "createdAt": at,
                "actorId": "u-head",
                "fromCycleId": old,
                "toCycleId": new,
            }

        document["moves"] = [
            move("2026-01-05T09:00:00.000Z", None, "c1"),
            move("2026-01-12T09:00:00.000Z", "c1", "c2"),
            move("2026-01-06T09:00:00.000Z", None, "c1", issue="i7"),
            move("2026-01-07T09:00:00.000Z", "c1", None, issue="i7"),
            move("2026-01-08T09:00:00.000Z", None, "gone", issue="i12"),  # a cycle that is not read: nothing to say
        ]
        done = run(company, document)
        rows = IssueActivity.objects.filter(field="cycles").order_by("created_at")
        assert [(r.issue.sequence_id, r.verb, r.old_value, r.new_value) for r in rows] == [
            (9, "created", "", "Cycle 1"),
            (7, "created", "", "Cycle 1"),
            (7, "deleted", "Cycle 1", ""),
            (9, "updated", "Cycle 1", "Second"),
        ]
        second = Cycle.objects.get(name="Second")
        assert (rows[3].old_identifier, rows[3].new_identifier) == (Cycle.objects.get(name="Cycle 1").id, second.id)
        assert rows[3].comment == "updated cycle from Cycle 1 to Second"
        assert CycleIssue.objects.get().created_at.isoformat() == "2026-01-12T09:00:00+00:00"
        assert done.made["cycle changes"] == 4

        again = run(company, document, overwrite=True)
        assert not again.made and IssueActivity.objects.filter(field="cycles").count() == 4

    def test_a_module(self, company, document):
        run(company, document)
        module = Module.objects.get()
        assert (module.status, module.lead) == ("in-progress", company["head"])
        assert module.description == "The portal\n\nMore of it\n\nMilestones:\n- Phase 1 (2026-03-01)"
        assert module.link_module.get().url == "https://example.com/plan"

    def test_people_with_no_login_here(self, company, document):
        done = run(company, document)
        assert not IssueAssignee.objects.filter(issue=item(12)).exists()
        assert item(12).created_by == company["admin"]
        assert any(note.startswith("gone has no login") for note in done.notes)
        comment = IssueComment.objects.get(external_id="k1")
        assert comment.actor == company["admin"]
        assert "<strong>gone</strong> in Linear:" in comment.comment_html
        assert "&lt;someone&gt;" in comment.comment_html
        reply = IssueComment.objects.get(external_id="k2")
        assert (reply.actor, reply.parent) == (company["head"], comment)

    def test_pages(self, company, document):
        run(company, document)
        pages = {page.name: page for page in Page.objects.all()}
        assert set(pages) == {"Reply", "Portal: project updates"}
        assert "<h1>Hello</h1>" in pages["Reply"].description_html and pages["Reply"].owned_by == company["head"]
        assert "On track" in pages["Portal: project updates"].description_html

    def test_a_title_too_long_is_whole_in_the_text(self, company, document):
        document["issues"][0]["title"] = "x" * 300
        run(company, document)
        assert len(item(7).name) == 255 and "x" * 300 in item(7).description_html


@pytest.mark.django_db
class TestAgain:
    def test_nothing_changes_when_nothing_changed(self, company, document):
        run(company, document)
        again = run(company, document)
        assert not again.made and not again.changed
        again = run(company, document, overwrite=True)
        assert not again.made and not again.changed

    def test_a_later_edit_in_linear_comes(self, company, document):
        run(company, document)
        document["issues"][1].update(
            title="Fix the whole roof", labelIds=[], cycle=None, updatedAt="2026-01-09T08:00:00.000Z"
        )
        document["issues"].append(an_issue(13))
        again = run(company, document)
        assert (again.made["work items"], again.changed["work items"]) == (1, 1)
        issue = item(9)
        assert issue.name == "Fix the whole roof" and issue.created_by == company["head"]
        assert not CycleIssue.objects.filter(issue=issue).exists()
        assert list(Label.objects.filter(label_issue__issue=issue, label_issue__deleted_at=None)) == [
            Label.objects.get(name="Phase 1")
        ]

    def test_a_later_edit_here_is_kept_unless_overwritten(self, company, document):
        run(company, document)
        issue = item(9)
        issue.name = "Edited here"
        issue.save()
        document["issues"][1].update(title="Edited there", updatedAt="2026-01-09T08:00:00.000Z")
        run(company, document)
        assert item(9).name == "Edited here"
        run(company, document, overwrite=True)
        assert item(9).name == "Edited there"

    def test_what_was_deleted_here_stays_deleted(self, company, document):
        run(company, document)
        Issue.objects.filter(pk=item(12).pk).delete()
        IssueComment.objects.filter(external_id="k1").delete()
        again = run(company, document, overwrite=True)
        assert not again.made
        assert item(12).deleted_at and not IssueComment.objects.filter(external_id="k1").exists()

    def test_a_number_taken_here(self, company, document):
        project = run(company, document).project
        Issue.objects.create(name="Made here", project=project, workspace=company["ws"])  # ENG-13
        document["issues"].append(an_issue(13))
        again = run(company, document)
        assert item(13).sequence_id == 14
        assert any("ENG-13 is ENG-14 here" in note for note in again.notes)

    def test_someone_who_joined_since(self, company, document):
        run(company, document)
        company["handler"].email = "gone@example.com"
        company["handler"].save()
        run(company, document, overwrite=True)
        assert IssueAssignee.objects.get(issue=item(12)).assignee == company["handler"]
        comment = IssueComment.objects.get(external_id="k1")
        assert comment.actor == company["handler"] and "in Linear:" not in comment.comment_html


@pytest.mark.django_db
class TestRefusals:
    def test_an_identifier_taken(self, company, document):
        Project.objects.create(name="Energy", identifier="ENG", workspace=company["ws"])
        with pytest.raises(LinearError, match="Energy has the identifier ENG already"):
            run(company, document)
        assert run(company, document, identifier="eng2").project.identifier == "ENG2"

    def test_a_failure_keeps_nothing(self, company, document):
        document["relations"][0]["type"] = None
        document["documents"][0]["createdAt"] = "not a date"
        document["updates"][0]["createdAt"] = None
        with pytest.raises(Exception):  # noqa: B017 (whatever it is, nothing is kept)
            run(company, document)
        assert not Project.objects.filter(external_source="linear").exists()


class FakeStorage:
    kept = {}

    def upload_file(self, file, key, content_type=None, extra_args=None):
        self.kept[key] = (file.read(), content_type)
        return True

    def delete_files(self, keys):
        for key in keys:
            self.kept.pop(key)


class FakeLinear:
    def __init__(self):
        self.asked = []

    def file(self, url):
        self.asked.append(url)
        return b"png", "image/png"


@pytest.mark.django_db
class TestFiles:
    @pytest.fixture(autouse=True)
    def storage(self, monkeypatch):
        FakeStorage.kept = {}
        monkeypatch.setattr(linear_import, "S3Storage", FakeStorage)

    def test_an_image_is_stored_once(self, company, document):
        api = FakeLinear()
        run(company, document, linear=api)
        asset = FileAsset.objects.get(external_source="linear")
        assert (asset.issue, asset.entity_type, asset.attributes["name"]) == (item(9), "ISSUE_DESCRIPTION", "roof.png")
        assert f'src="{asset.id}"' in item(9).description_html
        assert list(FakeStorage.kept.values()) == [(b"png", "image/png")]
        run(company, document, linear=api, overwrite=True)
        assert api.asked == [IMAGE]

    def test_without_a_key_it_stays_a_link(self, company, document):
        done = run(company, document)
        assert IMAGE in item(9).description_html
        assert len([note for note in done.notes if '"roof" is still a link to Linear' in note]) == 1

    def test_a_failure_removes_what_was_stored(self, company, document):
        document["updates"][0]["createdAt"] = None
        with pytest.raises(Exception):  # noqa: B017 (whatever it is, nothing is kept)
            run(company, document, linear=FakeLinear())
        assert FakeStorage.kept == {}


class TestReading:
    def answer(self, monkeypatch, reply):
        calls = []

        def fetch(method, url, headers, body):
            calls.append((url, headers, body))
            return reply(body)

        monkeypatch.setattr(linear, "fetch_json", fetch)
        return calls

    def test_every_page_and_only_the_teams_rows(self, monkeypatch):
        def reply(body):
            query, after = body["query"], body["variables"].get("after")
            if "team(id:" in query:
                return {"data": {"team": {"id": "t1", "key": "ENG", "name": "Engineering"}}}
            field = "teams" if " teams(" in query else query.split("{ ", 1)[1].split("(")[0]
            nodes, more = [], False
            if field == "teams":
                nodes = [{"id": "t1", "key": "ENG", "name": "Engineering"}, {"id": "t2", "key": "OPS", "name": "Ops"}]
            elif field == "issues":
                nodes, more = (
                    ([{"id": "i2", "trashed": True}, {"id": "i3"}], False) if after else ([{"id": "i1"}], True)
                )
            elif field == "attachments":
                nodes = [{"id": "a1", "issue": {"id": "i1"}}, {"id": "a2", "issue": {"id": "elsewhere"}}]
            page = {"nodes": nodes, "pageInfo": {"hasNextPage": more, "endCursor": "next"}}
            return {"data": {field: page}}

        calls = self.answer(monkeypatch, reply)
        document = read_team(Linear("the-key"), "eng")
        assert [row["id"] for row in document["issues"]] == ["i1", "i3"]
        assert [row["id"] for row in document["attachments"]] == ["a1"]
        assert set(linear.READS) <= set(document)
        assert {(url, headers["Authorization"]) for url, headers, _ in calls} == {(linear.API, "the-key")}

        with pytest.raises(LinearError, match=r"ENG \(Engineering\), OPS \(Ops\)"):
            read_team(Linear("the-key"))

    def test_the_changes_of_cycle_in_a_history_however_long(self, monkeypatch):
        def entry(n, old, new):
            return {"id": f"h{n}", "createdAt": f"2026-01-0{n}T09:00:00.000Z", "fromCycleId": old, "toCycleId": new}

        def reply(body):
            query, after = body["query"], body["variables"].get("after")
            if "team(id:" in query:
                return {"data": {"team": {"id": "t1", "key": "ENG", "name": "Engineering"}}}
            if "issue(id:" in query:  # the rest of the one long history
                assert (body["variables"]["id"], after) == ("i1", "more")
                page = {"nodes": [entry(1, None, "c1")], "pageInfo": {"hasNextPage": False, "endCursor": None}}
                return {"data": {"issue": {"history": page}}}
            field = "teams" if " teams(" in query else query.split("{ ", 1)[1].split("(")[0]
            nodes = []
            if field == "teams":
                nodes = [{"id": "t1", "key": "ENG", "name": "Engineering"}]
            elif field == "issues" and "history" in query:
                first = [entry(3, "c1", "c2"), entry(2, None, None), entry(4, "c2", "c2")]  # one change of cycle
                nodes = [
                    {"id": "i1", "history": {"nodes": first, "pageInfo": {"hasNextPage": True, "endCursor": "more"}}}
                ]
            elif field == "issues":
                nodes = [{"id": "i1"}]
            return {"data": {field: {"nodes": nodes, "pageInfo": {"hasNextPage": False, "endCursor": None}}}}

        self.answer(monkeypatch, reply)
        moves = read_team(Linear("the-key"))["moves"]
        assert [(m["id"], m["issue"], m["fromCycleId"], m["toCycleId"]) for m in moves] == [
            ("h1", "i1", None, "c1"),
            ("h3", "i1", "c1", "c2"),
        ]

    def test_linears_reason_is_said(self, monkeypatch):
        self.answer(monkeypatch, lambda body: {"errors": [{"message": "Query too complex"}]})
        with pytest.raises(LinearError, match="Query too complex"):
            read_team(Linear("the-key"))

    def test_a_refused_key_is_said_so(self, monkeypatch):
        def refuse(method, url, headers, body):
            raise linear.SourceError("api.linear.app refused the hook's credentials (401): check them.")

        monkeypatch.setattr(linear, "fetch_json", refuse)
        with pytest.raises(LinearError, match="^Linear refused the API key"):
            read_team(Linear("the-key"))

    def test_the_key_goes_to_linears_uploads_only(self, monkeypatch):
        class Answer:
            def __init__(self, status, headers):
                self.status_code, self.headers = status, headers

            def iter_content(self, size):
                return [b"png"]

            def close(self):
                pass

        given = {}

        def fetch(method, url, headers, **_):
            given[url] = headers
            if url == IMAGE:
                return Answer(302, {"Location": "https://files.example.com/roof"})
            return Answer(200, {"Content-Type": "image/png; x=1"})

        monkeypatch.setattr(linear, "pinned_fetch", fetch)
        assert Linear("the-key").file(IMAGE) == (b"png", "image/png")
        assert given == {IMAGE: {"Authorization": "the-key"}, "https://files.example.com/roof": {}}


@pytest.mark.django_db
class TestCommand:
    @pytest.fixture
    def path(self, tmp_path, document):
        path = tmp_path / "linear.json"
        path.write_text(json.dumps(document))
        return str(path)

    def test_a_dry_run_keeps_nothing(self, company, path, capsys):
        call_command("teamos_import_linear", workspace="harbour", from_file=path, dry_run=True)
        said = capsys.readouterr().out
        assert "Would add: 1 project" in said and "3 work items" in said and "Nothing was kept" in said
        assert not Project.objects.filter(external_source="linear").exists()

    def test_an_import(self, company, path, capsys):
        call_command("teamos_import_linear", workspace="harbour", from_file=path)
        assert "Done: the project Engineering (ENG)." in capsys.readouterr().out
        assert item(9).sequence_id == 9

    def test_who_and_where(self, company, path):
        with pytest.raises(CommandError, match='no workspace "nowhere"'):
            call_command("teamos_import_linear", workspace="nowhere", from_file=path)
        with pytest.raises(CommandError, match="not an admin of the Harbour workspace"):
            call_command("teamos_import_linear", workspace="harbour", actor="head@example.com", from_file=path)
