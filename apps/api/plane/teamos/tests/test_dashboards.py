# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Dashboards made of widgets (dashboards.py) and what their widgets count, for whoever is looking (widgets.py)."""

import datetime

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from plane.db.models import (
    Cycle,
    CycleIssue,
    Issue,
    IssueActivity,
    IssueAssignee,
    Module,
    ModuleIssue,
    Project,
    ProjectMember,
    State,
    Workspace,
)
from plane.teamos import dashboards, kpis, widgets
from plane.teamos.create_rules import access_of
from plane.teamos.models import Dashboard, Field, FieldValue, Widget

from .conftest import make_project
from .harbour import client_for, make_instance_admin, make_workspace_admin, user

LIST = "/api/teamos/workspaces/harbour/dashboards/"

# What a kind that counts by a field adds to the refusal of a choice it does not have (widgets.A_FIELD).
A_FIELD = ", or a field of the workspace (field:<its key>)."

KINDS_SAID = (
    "The kinds are: count, bar, bar_rows, line, table, list, checklist, leaderboard, team, people, modules, "
    "goal_progress, kpi_score, kpi_scorecard, kpi_people, goals, sprints, sprint_flow, sprint_bars, sprint_carry."
)


def one(dashboard_id):
    return f"{LIST}{dashboard_id}/"


def widget_url(dashboard_id, widget_id=None, data=False):
    url = f"{one(dashboard_id)}widgets/"
    if widget_id:
        url += f"{widget_id}/"
    return url + ("data/" if data else "")


@pytest.fixture
def board(claims):
    """Harbour's Claims project with work items, and a Survey project only Lena (head) is in. Lena is an admin of
    the workspace here, so the dashboards count everyone's work for her; Hugo and Harper are counted their own.

    - CLM: "Late" (Lena's, unstarted, high, assigned to Hugo, due 2020-01-01), "Guest's" (Harper's, a guest),
      "Closed" (completed), and three Plane does not list: an archived one, a draft and one in triage.
    - SRV: "Survey" (Lena's).
    """
    ws, project = claims["ws"], claims["project"]
    done = State.objects.create(project=project, workspace=ws, name="Done", group="completed", sequence=2)
    triage = State.triage_objects.get(project=project)

    def item(name, by, state=None, project=project, **more):
        made = Issue.objects.create(
            name=name,
            project=project,
            workspace=ws,
            state=state or claims["todo"],
            priority=more.pop("priority", "none"),
            **more,
        )
        # Plane's save() sets created_by from the request's user, and there is none here.
        Issue.all_objects.filter(id=made.id).update(created_by=by)
        return made

    late = item("Late", claims["head"], priority="high", target_date=datetime.date(2020, 1, 1))
    IssueAssignee.objects.create(issue=late, assignee=claims["handler"], project=project, workspace=ws)
    item("Guest's", claims["hr"])
    item("Closed", claims["head"], state=done)
    item("Archived", claims["head"], archived_at=timezone.now().date())
    item("Draft", claims["head"], is_draft=True)
    item("Triage", claims["head"], state=triage)
    survey = Project.objects.create(name="Survey", identifier="SRV", workspace=ws, created_by=claims["admin"])
    ProjectMember.objects.create(project=survey, workspace=ws, member=claims["head"], role=20)
    todo = State.objects.create(project=survey, workspace=ws, name="Todo", group="unstarted", sequence=1)
    item("Survey", claims["head"], state=todo, project=survey)
    make_workspace_admin(ws, claims["head"])
    return {"survey": survey, **claims}


def make(someone, name="Ops", **body):
    answer = client_for(someone).post(LIST, {"name": name, **body}, format="json")
    assert answer.status_code == 201, answer.json()
    return answer.json()["dashboard"]


def add(someone, dashboard_id, **body):
    body = {"kind": "count", "title": "Open", **body}
    answer = client_for(someone).post(widget_url(dashboard_id), body, format="json")
    assert answer.status_code == 201, answer.json()
    return answer.json()["widget"]


def behind(someone, dashboard_id, widget_id, **element):
    """The work items behind a figure of a widget (widget_items.py)."""
    answer = client_for(someone).get(widget_url(dashboard_id, widget_id) + "items/", element)
    assert answer.status_code == 200, answer.json()
    return answer.json()


def value(someone, dashboard_id, widget_id):
    answer = client_for(someone).get(widget_url(dashboard_id, widget_id, data=True))
    assert answer.status_code == 200, answer.json()
    return answer.json()


@pytest.mark.django_db
class TestDashboards:
    @pytest.mark.contract
    def test_made_private_and_shared(self, claims):
        company = claims
        made = make(company["head"], description="The team's week", project=str(claims["project"].id))
        assert made["owner"]["name"] == "Head" and made["mine"] and made["can_edit"]
        assert made["sharing"] == "private" and made["widgets"] == [] and made["description"] == "The team's week"

        handler = client_for(company["handler"])
        assert handler.get(LIST).json()["dashboards"] == []
        refused = handler.get(one(made["id"]))
        assert refused.status_code == 404
        assert refused.json() == {"error": dashboards.NOT_FOUND, "code": "not_found"}

        shared = client_for(company["head"]).patch(one(made["id"]), {"sharing": "workspace"}, format="json")
        assert shared.json()["dashboard"]["sharing"] == "workspace"
        seen = handler.get(LIST).json()["dashboards"]
        assert [d["name"] for d in seen] == ["Ops"] and seen[0]["mine"] is False and seen[0]["can_edit"] is False
        assert handler.get(one(made["id"])).status_code == 200

        refused = handler.patch(one(made["id"]), {"name": "Mine now"}, format="json")
        assert refused.status_code == 403
        assert refused.json() == {"error": dashboards.NOT_YOURS, "code": "not_allowed"}
        assert handler.delete(one(made["id"])).status_code == 403

    def test_a_shared_one_is_for_its_projects_members_and_one_of_no_project_for_everyone(self, board):
        """ADR 0041, 0045. Hugo is in Claims and not in Survey; Harper is the instance admin; the newcomer is in
        no project."""
        head = board["head"]
        ids = {
            name: make(head, name=name, sharing="workspace", project=project)["id"]
            for name, project in (
                ("Claims", str(board["project"].id)),
                ("Survey", str(board["survey"].id)),
                ("Company", None),
            )
        }
        sees = lambda who: [d["name"] for d in client_for(board[who]).get(LIST).json()["dashboards"]]  # noqa: E731
        assert sees("head") == ["Claims", "Company", "Survey"]  # her own
        assert sees("handler") == ["Claims", "Company"]
        # The newcomer and this admin of the workspace are in no project: the one of no project is theirs too.
        assert sees("newcomer") == ["Company"] and sees("admin") == ["Company"]
        assert sees("hr") == ["Claims", "Company", "Survey"]  # the instance admin
        handler = client_for(board["handler"])
        assert handler.get(one(ids["Company"])).status_code == 200
        refused = handler.get(one(ids["Survey"]))
        assert refused.status_code == 404 and refused.json()["error"] == dashboards.NOT_FOUND
        # Leaving the project takes its dashboards away, and leaves the one of no project.
        ProjectMember.objects.filter(project=board["project"], member=board["handler"]).update(is_active=False)
        assert sees("handler") == ["Company"]

    def test_an_admin_keeps_shared_dashboards_only(self, company):
        make_instance_admin(company["admin"])  # who sees every shared dashboard, whatever its project
        admin = client_for(company["admin"])
        private = make(company["head"], name="Private")
        assert admin.get(one(private["id"])).status_code == 404
        shared = make(company["head"], name="Shared", sharing="workspace")
        assert admin.patch(one(shared["id"]), {"name": "Kept"}, format="json").json()["dashboard"]["name"] == "Kept"
        refused = admin.patch(one(shared["id"]), {"sharing": "private"}, format="json")
        assert refused.status_code == 403
        assert refused.json()["error"] == "Only the dashboard's owner shares it or makes it private."
        assert admin.delete(one(shared["id"])).json() == {"deleted": True, "done": 'Deleted the dashboard "Kept".'}

    def test_the_list_puts_mine_first(self, claims):
        company = claims
        make(company["handler"], name="Zeta", sharing="workspace", project=str(claims["project"].id))
        make(company["head"], name="beta")
        make(company["head"], name="Alpha")
        listed = client_for(company["head"]).get(LIST).json()
        assert [d["name"] for d in listed["dashboards"]] == ["Alpha", "beta", "Zeta"]
        assert [k["kind"] for k in listed["kinds"]][0] == "count"
        assert listed["widths"] == [3, 4, 6, 8, 12] and listed["heights"] == [1, 2, 3, 4]
        assert listed["sharing"] == [
            {"id": "private", "label": "Only me"},
            {"id": "workspace", "label": "The members of its project; with no project, everyone in the workspace"},
        ]

    def test_names_and_refusals(self, company):
        head = client_for(company["head"])
        make(company["head"], name="Ops")
        taken = head.post(LIST, {"name": "ops"}, format="json")
        assert taken.status_code == 409 and taken.json()["error"] == 'You already have a dashboard called "ops".'
        make(company["handler"], name="Ops")  # another person's may have the same name
        assert head.post(LIST, {"name": " "}, format="json").json()["error"] == "The dashboard's name: type it."
        bad = head.post(LIST, {"name": "X", "sharing": "everyone"}, format="json")
        assert bad.json() == {
            "error": "Sharing: choose private or workspace.",
            "code": "invalid",
            "fields": {"sharing": "Sharing: choose private or workspace."},
        }

    def test_its_project_is_picked_when_it_is_made(self, board):
        survey = board["survey"]
        made = make(board["head"], project=str(survey.id))
        assert made["project"] == {"id": str(survey.id), "name": survey.name, "identifier": survey.identifier}
        assert make(board["head"], name="All")["project"] is None
        listed = client_for(board["head"]).get(LIST).json()
        assert [d["project"]["identifier"] if d["project"] else None for d in listed["dashboards"]] == [
            None,
            survey.identifier,
        ]
        head = client_for(board["head"])
        moved = head.patch(one(made["id"]), {"project": str(board["project"].id)}, format="json").json()
        assert moved["dashboard"]["project"]["id"] == str(board["project"].id)
        cleared = head.patch(one(made["id"]), {"project": None}, format="json").json()
        assert cleared["dashboard"]["project"] is None

    def test_a_project_the_maker_is_not_in_is_refused(self, board):
        other = Workspace.objects.create(name="Other", owner=board["admin"], slug="other")
        elsewhere = Project.objects.create(name="X", identifier="X", workspace=other, created_by=board["admin"])
        handler = client_for(board["handler"])
        for project in (board["survey"].id, elsewhere.id):  # the handler is not in Surveys
            answer = handler.post(LIST, {"name": "Ops", "project": str(project)}, format="json")
            assert answer.status_code == 400 and answer.json()["fields"] == {
                "project": "Project: choose one of your projects. This one is not in the workspace, is archived, or "
                "you are not a member of it."
            }
        bad = handler.post(LIST, {"name": "Ops", "project": "x"}, format="json")
        assert bad.json()["error"] == "Project: the id of a project you are a member of, or null for all of them."
        assert not Dashboard.objects.filter(name="Ops").exists()

    def test_an_admin_keeps_a_project_they_are_not_in(self, board):
        shared = make(board["head"], name="Surveys", sharing="workspace", project=str(board["survey"].id))
        make_instance_admin(board["admin"])
        admin = client_for(board["admin"])
        kept = admin.patch(one(shared["id"]), {"name": "Kept", "project": str(board["survey"].id)}, format="json")
        assert kept.status_code == 200 and kept.json()["dashboard"]["project"] == {"hidden": True}
        assert Dashboard.objects.get(id=shared["id"]).project_id == board["survey"].id

    def test_its_project_is_counted_never_named_to_a_viewer_not_in_it(self, board):
        """ADR 0010: Lena's shared dashboard counts Survey. Harper, the instance admin, sees it and is not in
        Survey: she is not told its name."""
        shared = make(board["head"], name="Field work", sharing="workspace", project=str(board["survey"].id))
        assert shared["project"]["identifier"] == "SRV"
        handler = client_for(board["hr"])
        listed = next(d for d in handler.get(LIST).json()["dashboards"] if d["id"] == shared["id"])
        opened = handler.get(one(shared["id"])).json()["dashboard"]
        for answer in (listed, opened):
            assert answer["project"] == {"hidden": True}
            assert "Survey" not in str(answer) and "SRV" not in str(answer)

    def test_deleting_takes_its_widgets(self, board):
        made = make(board["head"])
        add(board["head"], made["id"])
        client_for(board["head"]).delete(one(made["id"]))
        assert not Dashboard.objects.filter(id=made["id"]).exists()
        assert not Widget.objects.filter(dashboard_id=made["id"]).exists()


@pytest.mark.django_db
class TestWidgets:
    def test_added_at_the_end_with_the_kinds_size(self, board):
        made = make(board["head"])
        first = add(board["head"], made["id"])
        second = add(board["head"], made["id"], title="Mine", width=6, height=2, config={"assignee": "me"})
        assert (first["position"], first["width"], first["height"]) == (0, 3, 1)
        assert (second["position"], second["width"], second["height"]) == (1, 6, 2)
        assert first["config"] == {
            "state_groups": [],
            "priorities": [],
            "period": "all",
            "assignee": "anyone",
            "overdue": False,
            "where": [],
            "match": "all",
            "measure": "items",
            "compare": False,
            "alert": False,
            "target": None,
        }
        assert second["kind_label"] == "Number"
        widgets_now = client_for(board["head"]).get(one(made["id"])).json()["dashboard"]["widgets"]
        assert [w["title"] for w in widgets_now] == ["Open", "Mine"]

    @pytest.mark.parametrize(
        ("body", "message"),
        [
            (
                {"kind": "pie"},
                'There is no widget kind "pie". ' + KINDS_SAID,
            ),
            ({"title": ""}, "The widget's title: type it."),
            ({"width": 5}, "Width: choose 3, 4, 6, 8, 12."),
            ({"height": 9}, "Height: choose 1, 2, 3, 4."),
            ({"config": {"period": "decade"}}, "Period: choose one of all, 7d, 30d, 90d, 6m, 12m."),
            ({"config": {"period": ["7d"]}}, "Period: choose one of all, 7d, 30d, 90d, 6m, 12m."),
            ({"config": {"assignee": {"me": True}}}, "Assignee: choose one of anyone, me, nobody."),
            (
                {"kind": ["bar"]},
                "There is no widget kind \"['bar']\". " + KINDS_SAID,
            ),
            ({"config": {"state_groups": ["open"]}}, "State groups: choose from " + ", ".join(widgets.GROUPS) + "."),
            ({"config": {"assignee": "boss"}}, "Assignee: choose one of anyone, me, nobody."),
            ({"config": {"overdue": "yes"}}, "Overdue only must be true or false."),
            ({"config": []}, "A widget's settings are a JSON object."),
        ],
    )
    def test_refusals(self, board, body, message):
        made = make(board["head"])
        answer = client_for(board["head"]).post(
            widget_url(made["id"]), {"kind": "count", "title": "T", **body}, format="json"
        )
        assert answer.status_code == 400 and answer.json()["error"] == message

    def test_a_widget_does_not_pick_its_own_projects(self, board):
        made = make(board["head"])
        widget = add(board["head"], made["id"], config={"projects": [str(board["survey"].id)]})
        assert "projects" not in widget["config"]
        assert value(board["head"], made["id"], widget["id"])["value"] == 4  # all of Lena's, as the dashboard

    def test_changed_and_removed(self, board):
        head = client_for(board["head"])
        made = make(board["head"])
        widget = add(board["head"], made["id"])
        changed = head.patch(
            widget_url(made["id"], widget["id"]),
            {"title": "Late", "config": {"overdue": True}, "width": 4},
            format="json",
        ).json()["widget"]
        assert (changed["title"], changed["config"]["overdue"], changed["width"]) == ("Late", True, 4)
        refused = head.patch(widget_url(made["id"], widget["id"]), {"kind": "table"}, format="json")
        assert refused.json()["error"] == "A widget keeps its kind: add a widget of the other kind instead."
        assert head.delete(widget_url(made["id"], widget["id"])).json() == {"deleted": True, "done": 'Removed "Late".'}
        gone = head.patch(widget_url(made["id"], widget["id"]), {"title": "X"}, format="json")
        assert gone.status_code == 404

    def test_only_the_owner_adds_them(self, board):
        made = make(board["head"], sharing="workspace", project=str(board["project"].id))
        answer = client_for(board["handler"]).post(
            widget_url(made["id"]), {"kind": "count", "title": "T"}, format="json"
        )
        assert answer.status_code == 403 and answer.json()["error"] == dashboards.NOT_YOURS

    def test_arranged(self, board):
        head = client_for(board["head"])
        made = make(board["head"])
        a, b, c = (add(board["head"], made["id"], title=t)["id"] for t in "ABC")
        layout = [{"id": c, "width": 12, "height": 2}, {"id": a}, {"id": b, "width": 6}]
        arranged = head.patch(one(made["id"]), {"layout": layout}, format="json").json()["dashboard"]["widgets"]
        assert [(w["title"], w["position"], w["width"], w["height"]) for w in arranged] == [
            ("C", 0, 12, 2),
            ("A", 1, 3, 1),
            ("B", 2, 6, 1),
        ]
        stale = head.patch(one(made["id"]), {"layout": [{"id": a}, {"id": b}]}, format="json")
        assert stale.status_code == 409 and stale.json()["code"] == "stale"
        twice = head.patch(one(made["id"]), {"layout": [{"id": a}, {"id": a}, {"id": b}]}, format="json")
        assert twice.status_code == 409
        bad = head.patch(one(made["id"]), {"layout": [{"id": a, "width": 7}, {"id": b}, {"id": c}]}, format="json")
        assert bad.status_code == 400 and bad.json()["error"] == "Width: choose 3, 4, 6, 8, 12."
        assert [w.title for w in Widget.objects.filter(dashboard_id=made["id"]).order_by("position")] == ["C", "A", "B"]


@pytest.mark.django_db
class TestWhatWidgetsCount:
    def test_each_viewer_counts_what_they_may_see(self, board):
        made = make(board["head"], sharing="workspace", project=str(board["project"].id))
        widget = add(board["head"], made["id"])["id"]
        # Lena: the three of CLM that Plane lists.
        assert value(board["head"], made["id"], widget) == {
            "widget": widget,
            "kind": "count",
            "measure": "items",
            "value": 3,
            "before": None,
            "compared": False,
            "target": None,
            "alert": False,
            "hidden_projects": 0,
            "note": None,
        }
        # Hugo is no admin: he is counted the work items assigned to him ("Late"), not the project's.
        assert value(board["handler"], made["id"], widget)["value"] == 1
        # Harper, the instance admin, is a guest of CLM, where guests see only what they made.
        assert value(board["hr"], made["id"], widget)["value"] == 1
        Project.objects.filter(id=board["project"].id).update(guest_view_all_features=True)
        assert value(board["hr"], made["id"], widget)["value"] == 3
        # Someone who is not in the project does not see its dashboard.
        outside = client_for(board["newcomer"]).get(widget_url(made["id"], widget, data=True))
        assert outside.status_code == 404

    def test_a_project_the_viewer_is_not_in(self, board):
        made = make(board["head"], sharing="workspace", project=str(board["survey"].id))
        widget = add(board["head"], made["id"])["id"]
        assert value(board["head"], made["id"], widget)["value"] == 1
        # Hugo is not in Survey, so the dashboard is not his to open; Harper, the instance admin, opens it and
        # counts nothing of a project she is not in.
        assert client_for(board["handler"]).get(widget_url(made["id"], widget, data=True)).status_code == 404
        assert value(board["hr"], made["id"], widget) | {"widget": None} == {
            "widget": None,
            "kind": "count",
            "measure": "items",
            "value": 0,
            "before": None,
            "compared": False,
            "target": None,
            "alert": False,
            "hidden_projects": 1,
            "note": None,
        }
        ProjectMember.objects.filter(project=board["survey"], member=board["head"]).update(is_active=False)
        assert value(board["head"], made["id"], widget)["hidden_projects"] == 1

    def test_a_deleted_project_does_not_break_it(self, board):
        made = make(board["head"], project=str(board["survey"].id))
        widget = add(board["head"], made["id"])["id"]
        Project.all_objects.filter(id=board["survey"].id).update(deleted_at=timezone.now())  # Plane's soft delete
        answer = value(board["head"], made["id"], widget)
        assert (answer["value"], answer["hidden_projects"]) == (0, 1)
        Project.all_objects.filter(id=board["survey"].id).delete()  # gone for good: all the viewer's projects
        assert Dashboard.objects.get(id=made["id"]).project_id is None
        assert value(board["head"], made["id"], widget)["value"] == 3

    @pytest.mark.parametrize(
        ("config", "count"),
        [
            ({"state_groups": ["completed"]}, 1),
            ({"state_groups": ["backlog", "unstarted", "started"]}, 3),
            ({"priorities": ["high"]}, 1),
            ({"overdue": True}, 1),
            ({"assignee": "nobody"}, 3),
            ({"period": "30d"}, 4),
        ],
    )
    def test_the_filters(self, board, config, count):
        made = make(board["head"])
        widget = add(board["head"], made["id"], config=config)["id"]
        assert value(board["head"], made["id"], widget)["value"] == count

    def test_the_figures_of_all_its_widgets_in_one_answer(self, board):
        head = board["head"]
        made = make(head, project=str(board["project"].id))
        number, bars = add(head, made["id"])["id"], add(head, made["id"], kind="bar", title="B", config={})["id"]
        Widget.objects.filter(id=add(head, made["id"], title="Gone")["id"]).update(kind="gone")
        url = f"{one(made['id'])}data/"
        answer = client_for(head).get(url).json()
        assert answer["data"] == {n: value(head, made["id"], n) for n in (number, bars)}
        # One that cannot be counted says why, and leaves the others theirs.
        [refused] = answer["errors"].values()
        assert (refused["status"], refused["code"]) == (409, "unknown_kind")
        some = client_for(head).get(url, {"widgets": f"{bars},nothing"}).json()
        assert list(some["data"]) == [bars] and some["errors"]["nothing"]["status"] == 404
        # Private: nobody else reads it.
        assert client_for(board["handler"]).get(url).status_code == 404

    def test_a_change_locks_the_dashboard_before_it_reads_it(self, board):
        """Two changes at once: the second waits, then starts from what the first saved."""
        made = make(board["head"])
        access = access_of(board["head"], board["ws"])
        with CaptureQueriesContext(connection) as queries:
            dashboards.change_dashboard(access, made["id"], {"name": "Renamed"})
        on_it = [q["sql"] for q in queries if 'FROM "teamos_dashboard"' in q["sql"]]
        assert "FOR UPDATE" in on_it[0] and len(on_it) > 1

    def test_the_work_items_behind_a_number_and_a_bar(self, board):
        """What a click on a figure opens: the work items it counts, for whoever is looking."""
        head, handler = board["head"], board["handler"]
        made = make(head, sharing="workspace", project=str(board["project"].id))
        number = add(head, made["id"])["id"]
        [group] = behind(head, made["id"], number)["groups"]
        assert (group["id"], group["label"], group["total"], group["more"]) == ("items", "Work items", 3, 0)
        assert sorted(i["name"] for i in group["work_items"]) == ["Closed", "Guest's", "Late"]
        late = next(i for i in group["work_items"] if i["name"] == "Late")
        assert late["key"].startswith("CLM-") and late["state"] == "Todo" and late["assignees"] == ["Handler"]
        assert late["state_group"] == "unstarted"  # the page colours the state by its group
        # Harper is a guest who sees only what she made: her figure is 1, and so is her list.
        [hers] = behind(board["hr"], made["id"], number)["groups"]
        assert [i["name"] for i in hers["work_items"]] == ["Guest's"]

        states = add(head, made["id"], kind="bar", title="By state")["id"]
        names = lambda found: sorted(i["name"] for i in found["groups"][0]["work_items"])  # noqa: E731
        assert names(behind(head, made["id"], states, bar="unstarted")) == ["Guest's", "Late"]
        assert behind(head, made["id"], states, bar="completed")["groups"][0]["label"] == "Done"
        people = add(head, made["id"], kind="bar", title="By person", config={"by": "assignee"})["id"]
        his = behind(head, made["id"], people, bar=str(handler.id))
        assert names(his) == ["Late"] and his["groups"][0]["label"] == "Handler"
        nobody = behind(head, made["id"], people, bar="none")
        assert names(nobody) == ["Closed", "Guest's"] and nobody["groups"][0]["label"] == "Unassigned"
        for wrong in ({}, {"bar": "started"}, {"bar": "x"}):
            refused = client_for(head).get(widget_url(made["id"], people) + "items/", wrong)
            assert refused.status_code == 400 and refused.json()["error"] == "Bar: the id of one of the chart's bars."
        # A bar's id names nothing the person may not read: not a project they are not in, not a stranger.
        projects = add(head, made["id"], kind="bar", title="By project", config={"by": "project"})["id"]
        survey = str(board["survey"].id)
        assert behind(head, made["id"], projects, bar=survey)["groups"][0]["label"] == "Survey"
        hidden = behind(handler, made["id"], projects, bar=survey)["groups"][0]
        assert (hidden["label"], hidden["total"]) == ("A project", 0)
        stranger = user("stranger")  # of another workspace of the installation
        unknown = behind(handler, made["id"], people, bar=str(stranger.id))["groups"][0]
        assert (unknown["label"], unknown["total"]) == ("Former member", 0)
        table = add(head, made["id"], kind="table", title="Table")["id"]
        refused = client_for(head).get(widget_url(made["id"], table) + "items/")
        assert refused.json()["error"] == '"Table" has no list of work items behind its figures.'
        # Someone who does not see the dashboard does not see its work items.
        assert client_for(board["newcomer"]).get(widget_url(made["id"], number) + "items/").status_code == 404

    def test_the_work_items_behind_a_point_of_a_line(self, board):
        head = board["head"]
        made = make(head, project=str(board["project"].id))
        line = add(head, made["id"], kind="line", title="Flow", config={"period": "7d"})["id"]
        data = value(head, made["id"], line)
        last = len(data["points"]) - 1
        found = behind(head, made["id"], line, point=last)["groups"]
        # A group a line, each with the figure the chart draws at that point.
        assert [(g["id"], g["total"]) for g in found] == [(s["id"], s["values"][last]) for s in data["series"]]
        assert sorted(i["name"] for i in found[0]["work_items"]) == ["Closed", "Guest's", "Late"]
        assert behind(head, made["id"], line, point=0)["groups"][0]["total"] == data["series"][0]["values"][0]
        for wrong in ({}, {"point": "x"}, {"point": last + 1}, {"point": -1}):
            refused = client_for(head).get(widget_url(made["id"], line) + "items/", wrong)
            assert refused.status_code == 400
            assert refused.json()["error"] == "Point: the place of one of the chart's points, counted from 0."
        by_project = add(
            head, made["id"], kind="line", title="Done", config={"series": "completed_by_project", "period": "7d"}
        )["id"]
        drawn = value(head, made["id"], by_project)
        listed = behind(head, made["id"], by_project, point=last)["groups"]
        assert [(g["label"], g["total"]) for g in listed] == [(s["label"], s["values"][last]) for s in drawn["series"]]

    def test_assigned_to_whoever_is_looking(self, board):
        made = make(board["head"], sharing="workspace", project=str(board["project"].id))
        widget = add(board["head"], made["id"], config={"assignee": "me"})["id"]
        assert value(board["head"], made["id"], widget)["value"] == 0
        assert value(board["handler"], made["id"], widget)["value"] == 1

    def test_the_period_counts_back_from_now(self, board):
        Issue.objects.filter(name="Closed").update(created_at=timezone.now() - datetime.timedelta(days=40))
        made = make(board["head"], project=str(board["project"].id))
        widget = add(board["head"], made["id"], config={"period": "30d"})["id"]
        assert value(board["head"], made["id"], widget)["value"] == 2


def figures(someone, kind, config=None, name="Figures", project=None):
    """What a widget of this kind, with these settings, on a dashboard of this project, shows its maker."""
    made = make(someone, name=name, project=str(project.id) if project else None)
    widget = add(someone, made["id"], kind=kind, title=kind, config=config or {})
    return value(someone, made["id"], widget["id"])


def item_key(name):
    issue = Issue.objects.select_related("project").get(name=name)
    return f"{issue.project.identifier}-{issue.sequence_id}"


@pytest.mark.django_db
class TestKinds:
    def test_each_kind_and_its_options(self, board):
        kinds = client_for(board["head"]).get(LIST).json()["kinds"]
        assert [k["kind"] for k in kinds] == [
            "count",
            "bar",
            "bar_rows",
            "line",
            "table",
            "list",
            "checklist",
            "leaderboard",
            "team",
            "people",
            "modules",
            "goal_progress",
            "kpi_score",
            "kpi_scorecard",
            "kpi_people",
            "goals",
            "sprints",
            "sprint_flow",
            "sprint_bars",
            "sprint_carry",
        ]
        team = next(k for k in kinds if k["kind"] == "team")
        assert (team["label"], team["filters"], team["options"]) == ("Me and the team", False, [])
        bar = next(k for k in kinds if k["kind"] == "bar")
        assert [o["key"] for o in bar["options"]] == ["by", "stack", "limit"]
        assert bar["options"][0]["choices"][0] == {"id": "state_group", "label": "State"}
        assert (bar["width"], bar["height"], bar["filters"]) == (6, 2, True)

    def test_options_are_kept_with_their_defaults(self, board):
        made = make(board["head"])
        widget = add(board["head"], made["id"], kind="bar", title="By", config={"stack": True})
        assert widget["config"]["by"] == "state_group" and widget["config"]["stack"] is True
        assert widget["config"]["limit"] == 10 and widget["config"]["period"] == "all"
        assert (widget["width"], widget["height"]) == (6, 2)

    @pytest.mark.parametrize(
        ("kind", "config", "message"),
        [
            (
                "bar",
                {"by": "size"},
                f"Count by: choose one of state_group, priority, assignee, project, label, age{A_FIELD}",
            ),
            ("bar", {"stack": "yes"}, "Split each bar by state: choose one of false, true."),
            (
                "line",
                {"series": "burn"},
                "Lines: choose one of flow, completed_by_project, average_time, total_time.",
            ),
            ("table", {"rows": "label"}, f"A row per: choose one of project, assignee{A_FIELD}"),
            ("list", {"limit": 7}, "Work items at most: choose one of 5, 10, 20, 50, 100."),
            ("list", {"limit": True}, "Work items at most: choose one of 5, 10, 20, 50, 100."),
            ("list", {"limit": 10.0}, "Work items at most: choose one of 5, 10, 20, 50, 100."),
            (
                "bar",
                {"by": ["project"]},
                f"Count by: choose one of state_group, priority, assignee, project, label, age{A_FIELD}",
            ),
            (
                "list",
                {"sort": "size"},
                "Order: choose one of due, priority, updated, created, name, waiting, or a date field of the workspace "
                "(field:<its key>).",
            ),
            ("leaderboard", {"order": "best"}, "Show: choose one of most, least."),
        ],
    )
    def test_refused_options(self, board, kind, config, message):
        made = make(board["head"])
        answer = client_for(board["head"]).post(
            widget_url(made["id"]), {"kind": kind, "title": "T", "config": config}, format="json"
        )
        assert answer.status_code == 400 and answer.json()["error"] == message


@pytest.mark.django_db
class TestOwnFigures:
    """Someone who is neither the instance admin nor an admin of the workspace is counted the work items assigned
    to them (ADR 0043). Lena is an admin of the workspace; Hugo is not, and "Late" is assigned to him."""

    @pytest.mark.contract
    def test_a_member_is_counted_the_work_items_assigned_to_them(self, board):
        claims = board["project"]
        assert figures(board["head"], "count", name="Hers", project=claims)["value"] == 3
        assert figures(board["handler"], "count", name="His", project=claims)["value"] == 1
        listed = figures(board["handler"], "list", name="His list", project=claims)
        assert listed["total"] == 1 and [row["name"] for row in listed["items"]] == ["Late"]
        table = figures(board["handler"], "table", {"rows": "assignee"}, name="His table", project=claims)
        assert [(r["label"], r["total"]) for r in table["rows"]] == [("Handler", 1)]
        # The newcomer is in no project, and has none assigned.
        assert figures(board["newcomer"], "count", name="Theirs")["value"] == 0

    def test_whoever_shares_a_work_item_with_them_is_not_named(self, board):
        late = Issue.objects.get(name="Late")
        IssueAssignee.objects.create(
            issue=late, assignee=board["head"], project=board["project"], workspace=board["ws"]
        )
        his = figures(board["handler"], "bar", {"by": "assignee"}, name="His bars", project=board["project"])
        assert [(b["label"], b["total"]) for b in his["bars"]] == [("Handler", 1)]
        ranked = figures(board["handler"], "leaderboard", name="His rank", project=board["project"])
        assert [(p["name"], p["value"]) for p in ranked["people"]] == [("Handler", 1)]
        hers = figures(board["head"], "bar", {"by": "assignee"}, name="Her bars", project=board["project"])
        assert sorted((b["label"], b["total"]) for b in hers["bars"]) == [
            ("Handler", 1),
            ("Head", 1),
            ("Unassigned", 2),
        ]

    def test_the_instance_admin_is_counted_everyones(self, board):
        # Harper is the instance admin and no admin of the workspace; as a member of Claims she sees all of it.
        ProjectMember.objects.filter(project=board["project"], member=board["hr"]).update(role=15)
        assert figures(board["hr"], "count", name="Hers", project=board["project"])["value"] == 3

    def test_the_work_items_behind_a_number_are_the_viewers_own(self, board):
        made = make(board["head"], sharing="workspace", project=str(board["project"].id))
        number = add(board["head"], made["id"])["id"]
        [hers] = behind(board["head"], made["id"], number)["groups"]
        assert sorted(i["name"] for i in hers["work_items"]) == ["Closed", "Guest's", "Late"]
        [his] = behind(board["handler"], made["id"], number)["groups"]
        assert (his["total"], [i["name"] for i in his["work_items"]]) == (1, ["Late"])


@pytest.mark.django_db
class TestBarChart:
    def test_by_state_and_by_priority(self, board):
        by_state = figures(board["head"], "bar", {"stack": True})
        assert [(b["id"], b["label"], b["total"]) for b in by_state["bars"]] == [
            ("backlog", "Backlog", 0),
            ("unstarted", "Todo", 3),
            ("started", "In progress", 0),
            ("completed", "Done", 1),
            ("cancelled", "Cancelled", 0),
        ]
        assert by_state["total"] == 4 and by_state["stack"] is False and by_state["groups"] == []
        by_priority = figures(board["head"], "bar", {"by": "priority"}, name="P")
        assert {b["id"]: b["total"] for b in by_priority["bars"]} == {
            "urgent": 0,
            "high": 1,
            "medium": 0,
            "low": 0,
            "none": 3,
        }

    def test_by_assignee_split_by_state(self, board):
        answer = figures(board["head"], "bar", {"by": "assignee", "stack": True})
        assert [(b["label"], b["total"]) for b in answer["bars"]] == [("Handler", 1), ("Unassigned", 3)]
        assert answer["bars"][1]["counts"] == {
            "backlog": 0,
            "unstarted": 2,
            "started": 0,
            "completed": 1,
            "cancelled": 0,
        }
        assert [g["label"] for g in answer["groups"]] == ["Backlog", "Todo", "In progress", "Done", "Cancelled"]
        assert answer["notes"] == [widgets.TWICE]

    def test_by_project_most_first(self, board):
        answer = figures(board["head"], "bar", {"by": "project", "limit": 5})
        assert [(b["label"], b["total"]) for b in answer["bars"]] == [("Claims", 3), ("Survey", 1)]
        assert answer["more"] == 0 and "counts" not in answer["bars"][0]


@pytest.mark.django_db
class TestHorizontalBars:
    def test_a_bar_a_state_in_the_order_of_the_workflow(self, board):
        made = make(board["head"], project=str(board["project"].id))
        widget = add(board["head"], made["id"], kind="bar_rows", title="By state")
        assert widget["config"]["show"] == "state" and widget["config"]["limit"] == 10
        answer = value(board["head"], made["id"], widget["id"])
        assert [(b["id"], b["label"], b["total"], b["group"]) for b in answer["bars"]] == [
            ("Todo", "Todo", 2, "unstarted"),
            ("Done", "Done", 1, "completed"),
        ]
        assert (answer["show"], answer["total"], answer["more"], answer["notes"]) == ("state", 3, 0, [])
        todo = behind(board["head"], made["id"], widget["id"], bar="Todo")["groups"][0]
        assert (todo["label"], sorted(i["name"] for i in todo["work_items"])) == ("Todo", ["Guest's", "Late"])
        for wrong in ({}, {"bar": "Doing"}):
            refused = client_for(board["head"]).get(widget_url(made["id"], widget["id"]) + "items/", wrong)
            assert refused.status_code == 400 and refused.json()["error"] == "Bar: the id of one of the chart's bars."

    def test_the_open_work_items_a_bar_an_assignee(self, board):
        made = make(board["head"], project=str(board["project"].id))
        config = {"show": "open_assignee"}
        widget = add(board["head"], made["id"], kind="bar_rows", title="Open", config=config)["id"]
        answer = value(board["head"], made["id"], widget)
        # "Closed" is completed, so it is not counted: "Late" is Hugo's, "Guest's" nobody's.
        assert [(b["label"], b["total"]) for b in answer["bars"]] == [("Handler", 1), ("Unassigned", 1)]
        assert answer["total"] == 2 and answer["notes"] == [widgets.TWICE]
        his = behind(board["head"], made["id"], widget, bar=str(board["handler"].id))["groups"][0]
        assert (his["label"], [i["name"] for i in his["work_items"]]) == ("Handler", ["Late"])
        nobody = behind(board["head"], made["id"], widget, bar="none")["groups"][0]
        assert [i["name"] for i in nobody["work_items"]] == ["Guest's"]

    def test_what_it_shows_is_one_of_its_choices(self, board):
        made = make(board["head"])
        answer = client_for(board["head"]).post(
            widget_url(made["id"]), {"kind": "bar_rows", "title": "T", "config": {"show": "priority"}}, format="json"
        )
        assert answer.status_code == 400
        assert answer.json()["error"] == f"Show: choose one of state, open_assignee{A_FIELD}"


@pytest.mark.django_db
class TestLineChart:
    def test_created_and_completed_per_day(self, board):
        answer = figures(board["head"], "line", {"period": "30d"})
        assert answer["unit"] == "day" and len(answer["points"]) == 31
        created, completed = answer["series"]
        assert (created["label"], sum(created["values"]), created["values"][-1]) == ("Created", 4, 4)
        assert (completed["label"], sum(completed["values"])) == ("Completed", 1)

    def test_at_least_a_week_and_months_for_a_long_time(self, board):
        assert len(figures(board["head"], "line", {"period": "7d"})["points"]) == 8
        long_ago = timezone.now() - datetime.timedelta(days=400)
        Issue.objects.filter(name="Survey").update(created_at=long_ago)
        answer = figures(board["head"], "line", {"period": "all"}, name="All")
        assert answer["unit"] == "month"
        assert answer["points"][0] == long_ago.date().replace(day=1).isoformat()
        assert sum(answer["series"][0]["values"]) == 4

    def test_completed_one_line_per_project(self, board, monkeypatch):
        answer = figures(board["head"], "line", {"series": "completed_by_project"})
        assert [(s["label"], sum(s["values"])) for s in answer["series"]] == [("Claims", 1), ("Survey", 0)]
        monkeypatch.setattr(widgets, "MAX_LINES", 1)
        folded = figures(board["head"], "line", {"series": "completed_by_project"}, name="Folded")
        assert [(s["id"], s["label"], sum(s["values"])) for s in folded["series"]] == [("other", "Other projects", 1)]
        assert folded["more"] == 2


@pytest.mark.django_db
class TestTable:
    def test_a_row_per_project_with_a_total(self, board):
        empty = Project.objects.create(name="Empty", identifier="EMP", workspace=board["ws"], created_by=board["admin"])
        ProjectMember.objects.create(project=empty, workspace=board["ws"], member=board["head"], role=20)
        answer = figures(board["head"], "table")
        rows = [
            (r["label"], r["identifier"], r["total"], r["pending"], r["completed"], r["overdue"])
            for r in answer["rows"]
        ]
        assert rows == [("Claims", "CLM", 3, 2, 1, 1), ("Survey", "SRV", 1, 1, 0, 0), ("Empty", "EMP", 0, 0, 0, 0)]
        assert answer["totals"] == {
            "total": 4,
            "pending": 3,
            "started": 0,
            "completed": 1,
            "cancelled": 0,
            "overdue": 1,
        }
        assert [c["label"] for c in answer["columns"]] == [
            "Total",
            "Pending",
            "In progress",
            "Completed",
            "Cancelled",
            "Overdue",
        ]
        alone = figures(board["handler"], "table", name="Handler's")
        assert [r["label"] for r in alone["rows"]] == ["Claims"] and alone["totals"] is None

    def test_a_row_per_assignee_and_the_unassigned(self, board):
        answer = figures(board["head"], "table", {"rows": "assignee"})
        rows = [(r["label"], r["total"], r["pending"], r["completed"], r["overdue"]) for r in answer["rows"]]
        assert rows == [("Handler", 1, 1, 0, 1), ("Unassigned", 3, 2, 1, 0)]
        assert answer["totals"]["total"] == 4 and answer["notes"] == [widgets.TWICE]


@pytest.mark.django_db
class TestWorkItemList:
    def test_the_work_items_soonest_due_first(self, board):
        answer = figures(board["head"], "list")
        assert answer["total"] == 4 and len(answer["items"]) == 4
        first = answer["items"][0]
        assert (first["key"], first["name"], first["priority"], first["overdue"]) == (
            item_key("Late"),
            "Late",
            "high",
            True,
        )
        assert first["assignees"] == ["Handler"] and first["state"] == {"name": "Todo", "group": "unstarted"}
        assert first["target_date"] == "2020-01-01" and first["project"]["identifier"] == "CLM"
        assert all(row["overdue"] is False for row in answer["items"][1:])

    def test_at_most_and_only_what_the_viewer_sees(self, board):
        answer = figures(board["head"], "list", {"limit": 5, "sort": "priority", "state_groups": ["unstarted"]})
        assert answer["total"] == 3 and answer["items"][0]["name"] == "Late"
        guest = figures(board["hr"], "list", name="Guest")
        assert [row["name"] for row in guest["items"]] == ["Guest's"]


@pytest.mark.django_db
class TestLeaderboard:
    def test_most_and_fewest_among_those_with_work_in_the_project(self, board):
        most = figures(board["head"], "leaderboard")
        # Harper is a guest of Claims, so not on it; Lena is a member with no work item of Claims assigned to her,
        # so she is not ranked either.
        assert [(p["name"], p["value"]) for p in most["people"]] == [("Handler", 1)]
        assert most["population"] == 1 and most["order"] == "most"
        # Someone with work in the project, and none that the widget counts, still counts, with 0.
        none = figures(board["head"], "leaderboard", {"state_groups": ["cancelled"], "order": "least"}, name="Least")
        assert [(p["name"], p["value"]) for p in none["people"]] == [("Handler", 0)]

    def test_a_project_where_no_one_is_assigned_ranks_no_one(self, board):
        answer = figures(board["head"], "leaderboard", project=board["survey"])
        assert answer["people"] == [] and answer["population"] == 0


@pytest.mark.django_db
class TestTemplatesAndCopies:
    def test_started_from_the_work_overview(self, board):
        listed = client_for(board["head"]).get(LIST).json()["templates"]
        assert [(t["id"], t["name"], t["widget_count"]) for t in listed] == [
            ("overview", "Work overview", 11),
            ("goals", "Company goals", 1),
            ("sprints", "Sprints", 3),
        ]
        made = make(board["head"], name="Overview", template="overview")
        assert [(w["kind"], w["title"]) for w in made["widgets"]][:5] == [
            ("count", "Pending work items"),
            ("count", "In progress work items"),
            ("count", "Completed work items"),
            ("count", "Overdue work items"),
            ("bar", "Work items by state"),
        ]
        assert [w["position"] for w in made["widgets"]] == list(range(11))
        assert made["widgets"][4]["config"]["limit"] == 10  # its settings checked, as a widget added by hand
        shown = {w["title"]: value(board["head"], made["id"], w["id"]) for w in made["widgets"]}
        assert shown["Pending work items"]["value"] == 3 and shown["Overdue work items"]["value"] == 1
        assert shown["By project"]["totals"]["total"] == 4
        assert [row["name"] for row in shown["Overdue, the longest overdue first"]["items"]] == ["Late"]

    def test_a_copy_is_its_own(self, board):
        shared = make(board["head"], name="Team", sharing="workspace", project=str(board["project"].id))
        add(board["head"], shared["id"], title="Open", config={"state_groups": ["unstarted"]})
        add(board["head"], shared["id"], kind="list", title="Late ones", config={"overdue": True})
        copy = make(board["handler"], name="Mine", copy_of=shared["id"])
        assert copy["mine"] and copy["sharing"] == "private"
        assert [(w["kind"], w["title"], w["config"]) for w in copy["widgets"]] == [
            (w.kind, w.title, w.config) for w in Widget.objects.filter(dashboard_id=shared["id"]).order_by("position")
        ]
        client_for(board["handler"]).delete(widget_url(copy["id"], copy["widgets"][0]["id"]))
        assert Widget.objects.filter(dashboard_id=shared["id"]).count() == 2

    @pytest.mark.parametrize(
        ("body", "status", "message"),
        [
            ({"template": "kpi"}, 400, 'There is no template "kpi". The templates are: overview, goals, sprints.'),
            (
                {"template": "overview", "copy_of": "x"},
                400,
                "Start from a template or from a copy of a dashboard, not both.",
            ),
            ({"copy_of": "x"}, 400, "Copy of: the id of a dashboard you see."),
        ],
    )
    def test_refused(self, board, body, status, message):
        answer = client_for(board["head"]).post(LIST, {"name": "New", **body}, format="json")
        assert answer.status_code == status and answer.json()["error"] == message
        assert not Dashboard.objects.filter(name="New").exists()

    def test_no_copy_of_someone_elses_private_dashboard(self, board):
        private = make(board["head"], name="Private")
        answer = client_for(board["handler"]).post(LIST, {"name": "Mine", "copy_of": private["id"]}, format="json")
        assert answer.status_code == 404 and answer.json()["error"] == dashboards.NOT_FOUND


# ---- measures: completed, and the time in progress from Plane's record of state changes ------------------------
def ago(days, hours=0.0):
    return timezone.now() - datetime.timedelta(days=days, hours=hours)


@pytest.fixture
def jobs(company):
    """Harbour's Surveys project (SVY): the head its admin, and an admin of the workspace (the dashboards count
    everyone's work for her); the handler a member, and five work items whose state changes Plane recorded, times
    counted back from now:

    - A (the handler's): Doing for an hour 2 days ago, then Done.
    - B (the handler's): Doing for an hour 3 days ago, back to To do; Doing for half an hour 2 days ago, then Done.
    - C (the head's): Doing for two hours yesterday, then Done.
    - D (the head's): Doing since an hour ago.
    - E (the handler's): made 45 days ago, Doing for half an hour 40 days ago, then Done (the 30 days before).
    """
    ws = company["ws"]
    project = make_project(company, name="Surveys", identifier="SVY")
    for who, role in ((company["head"], 20), (company["handler"], 15)):
        ProjectMember.objects.create(project=project, workspace=ws, member=who, role=role)
    make_workspace_admin(ws, company["head"])
    states = {s.name: s for s in State.objects.filter(project=project)}
    todo, doing, done = states["To do"], states["Doing"], states["Done"]

    def item(name, who, made, moves):
        issue = Issue.objects.create(project=project, workspace=ws, name=name, state=todo)
        IssueAssignee.objects.create(issue=issue, assignee=who, project=project, workspace=ws)
        state, completed = todo, None
        for to, at in moves:
            change = IssueActivity.objects.create(
                issue=issue,
                project=project,
                workspace=ws,
                verb="updated",
                field="state",
                old_value=state.name,
                new_value=to.name,
                old_identifier=state.id,
                new_identifier=to.id,
                actor=who,
            )
            IssueActivity.objects.filter(id=change.id).update(created_at=at)
            state, completed = to, (at if to.group == "completed" else None)
        Issue.all_objects.filter(id=issue.id).update(created_at=made, state=state, completed_at=completed)
        return issue

    handler, head = company["handler"], company["head"]
    item("A", handler, ago(5), [(doing, ago(2, 5)), (done, ago(2, 4))])
    item("B", handler, ago(5), [(doing, ago(3, 5)), (todo, ago(3, 4)), (doing, ago(2, 3)), (done, ago(2, 2.5))])
    item("C", head, ago(4), [(doing, ago(1, 4)), (done, ago(1, 2))])
    item("D", head, ago(1), [(doing, ago(0, 1))])
    item("E", handler, ago(45), [(doing, ago(40, 2)), (done, ago(40, 1.5))])
    return {"project": project, **company}


def in_jobs(jobs, **config):
    return {"period": "30d", **config}


@pytest.mark.django_db
class TestMeasures:
    @pytest.mark.parametrize(
        ("measure", "now", "before"),
        [
            ("items", 4, 1),  # created in the period: A to D; E before it
            ("completed", 3, 1),  # A, B and C; E before
            ("average_time", 90, 30),  # A 60, B 60 + 30, C 120; E 30
            ("total_time", 330, 30),  # 60 + 90 + 120, and D's hour so far
        ],
    )
    def test_a_number_against_the_period_before(self, jobs, measure, now, before):
        made = make(jobs["head"], project=str(jobs["project"].id))
        config = in_jobs(jobs, measure=measure, compare=True)
        widget = add(jobs["head"], made["id"], title="T", config=config)
        data = value(jobs["head"], made["id"], widget["id"])
        assert (data["measure"], data["value"], data["before"], data["compared"]) == (measure, now, before, True)

    def test_no_period_before_all_time(self, jobs):
        made = make(jobs["head"], project=str(jobs["project"].id))
        answer = client_for(jobs["head"]).post(
            widget_url(made["id"]), {"kind": "count", "title": "T", "config": {"compare": True}}, format="json"
        )
        assert answer.status_code == 400
        assert answer.json()["error"] == (
            "Compare with the period before: choose a period; All time has none before it."
        )

    def test_a_leaderboard_by_time(self, jobs):
        made = make(jobs["head"], project=str(jobs["project"].id))
        board = add(jobs["head"], made["id"], kind="leaderboard", title="L", config=in_jobs(jobs, measure="total_time"))
        people = value(jobs["head"], made["id"], board["id"])["people"]
        assert [(p["id"], p["value"]) for p in people] == [
            (str(jobs["head"].id), 180),
            (str(jobs["handler"].id), 150),
        ]
        board = add(
            jobs["head"], made["id"], kind="leaderboard", title="A", config=in_jobs(jobs, measure="average_time")
        )
        people = value(jobs["head"], made["id"], board["id"])["people"]
        assert [(p["id"], p["value"]) for p in people] == [(str(jobs["head"].id), 120), (str(jobs["handler"].id), 75)]

    def test_a_table_of_measures_with_its_own_labels(self, jobs):
        made = make(jobs["head"], project=str(jobs["project"].id))
        labels = {"completed": "Surveys", "total_time": "Time on survey", "pending": ""}
        config = in_jobs(jobs, rows="assignee", columns="measures", labels=labels)
        widget = add(jobs["head"], made["id"], kind="table", title="By surveyor", config=config)
        assert widget["config"]["labels"] == {"completed": "Surveys", "total_time": "Time on survey"}
        data = value(jobs["head"], made["id"], widget["id"])
        assert [c["label"] for c in data["columns"]] == ["Surveys", "Average time in progress", "Time on survey"]
        rows = [(r["id"], r["completed"], r["average_time"], r["total_time"]) for r in data["rows"]]
        assert rows == [(str(jobs["handler"].id), 2, 75, 150), (str(jobs["head"].id), 1, 120, 180)]
        assert data["totals"] == {"completed": 3, "average_time": 90, "total_time": 330}

    def test_labels_name_figures_the_kind_has(self, jobs):
        made = make(jobs["head"], project=str(jobs["project"].id))
        answer = client_for(jobs["head"]).post(
            widget_url(made["id"]),
            {"kind": "table", "title": "T", "config": {"labels": {"speed": "Speed"}}},
            format="json",
        )
        assert answer.json()["error"] == (
            'Labels: there is no figure "speed". The figures are: total, pending, started, completed, cancelled, '
            "overdue, average_time, total_time."
        )
        answer = client_for(jobs["head"]).post(
            widget_url(made["id"]),
            {"kind": "table", "title": "T", "config": {"labels": {"total": "x" * 41}}},
            format="json",
        )
        assert answer.json()["error"] == "Labels: each is a text of up to 40 characters."

    def test_a_line_of_time_in_progress(self, jobs):
        made = make(jobs["head"], project=str(jobs["project"].id))
        config = in_jobs(jobs, series="total_time", period="7d", labels={"total_time": "Time on survey"})
        widget = add(jobs["head"], made["id"], kind="line", title="Time", config=config)
        data = value(jobs["head"], made["id"], widget["id"])
        assert data["minutes"] is True and data["unit"] == "day"
        [line] = data["series"]
        assert line["label"] == "Time on survey" and sum(line["values"]) == 330

    @pytest.mark.parametrize("series", ["total_time", "average_time"])
    def test_a_line_of_time_reads_the_state_changes_once(self, jobs, series):
        made = make(jobs["head"], project=str(jobs["project"].id))
        config = in_jobs(jobs, series=series, period="30d")
        widget = add(jobs["head"], made["id"], kind="line", title="Time", config=config)
        with CaptureQueriesContext(connection) as queries:
            data = value(jobs["head"], made["id"], widget["id"])
        assert len(data["points"]) > 7 and any(data["series"][0]["values"])
        assert sum('"issue_activities"."old_identifier"' in q["sql"] for q in queries) == 1

    def test_a_look_at_another_period_than_the_widgets_own(self, jobs):
        made = make(jobs["head"], project=str(jobs["project"].id))
        widget = add(jobs["head"], made["id"], kind="line", title="Flow", config=in_jobs(jobs, period="7d"))
        url = widget_url(made["id"], widget["id"], data=True)
        assert value(jobs["head"], made["id"], widget["id"])["unit"] == "day"
        longer = client_for(jobs["head"]).get(url, {"period": "90d"})
        assert longer.status_code == 200 and longer.json()["unit"] == "week"
        # Nothing is saved: the widget keeps its own period.
        assert value(jobs["head"], made["id"], widget["id"])["unit"] == "day"
        refused = client_for(jobs["head"]).get(url, {"period": "fortnight"})
        assert refused.status_code == 400
        assert refused.json()["error"] == "Period: choose one of all, 7d, 30d, 90d, 6m, 12m."

    def test_a_dashboard_times_between_two_fields_of_its_project(self, jobs):
        ws, project = jobs["project"].workspace, jobs["project"]
        began, ended, note = (
            Field.objects.create(workspace=ws, key=key, label=key.capitalize(), type=kind)
            for key, kind in (("began", "datetime"), ("ended", "datetime"), ("note", "text"))
        )
        # A (the handler's) ran 10 minutes by the clock, C (the head's) 20: neither is its time in progress.
        for name, minutes in (("A", 10), ("C", 20)):
            issue = Issue.objects.get(project=project, name=name)
            FieldValue.objects.create(workspace=ws, issue=issue, field=began, value_datetime=ago(1, 5))
            FieldValue.objects.create(
                workspace=ws, issue=issue, field=ended, value_datetime=ago(1, 5) + datetime.timedelta(minutes=minutes)
            )
            FieldValue.objects.create(workspace=ws, issue=issue, field=note, value_text="x")
        head = client_for(jobs["head"])
        made = make(jobs["head"], project=str(project.id))
        config = in_jobs(jobs, measure="average_time", order="least")
        board = add(jobs["head"], made["id"], kind="leaderboard", title="Fastest", config=config)
        read = head.get(one(made["id"])).json()["dashboard"]
        assert read["time"] is None
        assert read["time_fields"] == [{"key": "began", "label": "Began"}, {"key": "ended", "label": "Ended"}]
        changed = head.patch(one(made["id"]), {"time": {"start": "began", "end": "ended"}}, format="json")
        assert changed.json()["dashboard"]["time"] == {"start": "began", "end": "ended"}
        people = value(jobs["head"], made["id"], board["id"])["people"]
        assert [(p["id"], p["value"]) for p in people] == [(str(jobs["handler"].id), 10), (str(jobs["head"].id), 20)]
        for time, said in (
            ({"start": "began", "end": "note"}, "choose two date and time fields of the dashboard's project"),
            ({"start": "began", "end": "began"}, "the start and the end are two different fields"),
        ):
            refused = head.patch(one(made["id"]), {"time": time}, format="json")
            assert refused.status_code == 400 and said in refused.json()["error"]
        # Back to the time in progress.
        assert head.patch(one(made["id"]), {"time": None}, format="json").json()["dashboard"]["time"] is None
        people = value(jobs["head"], made["id"], board["id"])["people"]
        assert [(p["id"], p["value"]) for p in people] == [(str(jobs["handler"].id), 75), (str(jobs["head"].id), 120)]

    def test_the_work_items_in_progress_by_how_long(self, jobs):
        # D has been in progress for an hour. Another, F, started work 10 days ago and is still in progress.
        project, ws = jobs["project"], jobs["project"].workspace
        doing = State.objects.get(project=project, name="Doing")
        todo = State.objects.get(project=project, name="To do")
        late = Issue.objects.create(project=project, workspace=ws, name="F", state=doing)
        change = IssueActivity.objects.create(
            issue=late,
            project=project,
            workspace=ws,
            verb="updated",
            field="state",
            old_identifier=todo.id,
            new_identifier=doing.id,
            actor=jobs["head"],
        )
        IssueActivity.objects.filter(id=change.id).update(created_at=ago(10))
        Issue.all_objects.filter(id=late.id).update(created_at=ago(12))
        data = figures(jobs["head"], "bar", in_jobs(jobs, by="age"), project=project)
        assert [(b["label"], b["total"]) for b in data["bars"]] == [
            ("Under a day", 1),
            ("1 to 3 days", 0),
            ("3 to 7 days", 0),
            ("1 to 2 weeks", 1),
            ("2 to 4 weeks", 0),
            ("Over 4 weeks", 0),
        ]
        assert data["total"] == 2 and data["stack"] is False
        # Each bar comes with its work items, for the page to list.
        [item] = data["bars"][3]["items"]
        assert (item["key"], item["name"], item["state"], item["assignees"]) == ("SVY-6", "F", "Doing", [])
        assert item["state_group"] == "started"
        assert [i["name"] for i in data["bars"][0]["items"]] == ["D"]

    def test_the_figures_a_kind_offers(self, jobs):
        kinds = {k["kind"]: k for k in client_for(jobs["head"]).get(LIST).json()["kinds"]}
        table = {f["id"]: f["when"] for f in kinds["table"]["figures"]}
        assert table["completed"] is None and table["pending"] == {"key": "columns", "value": "states"}
        assert table["average_time"] == {"key": "columns", "value": "measures"}
        assert [o["key"] for o in kinds["count"]["options"]] == ["measure", "compare", "alert"]
        assert kinds["count"]["figures"] == [] and kinds["leaderboard"]["options"][0]["key"] == "measure"


@pytest.mark.django_db
class TestSprints:
    """Two sprints of Surveys: one that ended 20 days ago with A and E (both closed), and the running one with B
    and C (closed) and D (open)."""

    @pytest.fixture
    def sprints(self, jobs):
        project, head = jobs["project"], jobs["head"]
        for name, start, end, items in (
            ("Sprint 1", ago(27), ago(20), ("A", "E")),
            ("Sprint 2", ago(4), ago(-3), ("B", "C", "D")),
            ("No dates", None, None, ("A",)),
        ):
            cycle = Cycle.objects.create(
                project=project, workspace=project.workspace, name=name, start_date=start, end_date=end, owned_by=head
            )
            for item in items:
                issue = Issue.objects.get(project=project, name=item)
                CycleIssue.objects.create(cycle=cycle, issue=issue, project=project, workspace=project.workspace)
        return jobs

    def test_each_sprint_with_its_work_items_closed_and_open(self, sprints):
        head = sprints["head"]
        made = make(head, project=str(sprints["project"].id))
        widget = add(head, made["id"], kind="sprints", title="Sprints", config={"period": "30d"})
        data = value(head, made["id"], widget["id"])
        [group] = data["groups"]
        assert data["mode"] == "period" and group["label"] == "Last 30 days"
        rows = [(s["name"], s["running"], s["total"], s["closed"], s["open"], s["percent"]) for s in group["sprints"]]
        assert rows == [("Sprint 1", False, 2, 2, 0, 100), ("Sprint 2", True, 3, 2, 1, 67)]
        assert group["totals"] == {
            "sprints": 2,
            "total": 5,
            "closed": 4,
            "open": 1,
            "percent": 80,
            "closed_per_sprint": 2.0,
        }
        # A look at the last 7 days has the running sprint alone, and saves nothing.
        url = widget_url(made["id"], widget["id"], data=True)
        week = client_for(head).get(url, {"period": "7d"}).json()
        assert [s["name"] for s in week["groups"][0]["sprints"]] == ["Sprint 2"]
        assert len(value(head, made["id"], widget["id"])["groups"][0]["sprints"]) == 2
        refused = client_for(head).get(url, {"period": "6m"})
        assert (
            refused.status_code == 400 and refused.json()["error"] == "Compare: choose one of 7d, 30d, 90d, quarters."
        )

    def test_two_quarters_side_by_side(self, sprints):
        head = sprints["head"]
        made = make(head, project=str(sprints["project"].id))
        widget = add(head, made["id"], kind="sprints", title="Sprints", config={"period": "quarters"})
        data = value(head, made["id"], widget["id"])
        year, quarter = kpis.quarter_of(timezone.now().date())
        before = kpis.quarter_before(year, quarter)
        assert data["mode"] == "quarters"
        assert [g["label"] for g in data["groups"]] == [kpis.quarter_label(*before), kpis.quarter_label(year, quarter)]
        url = widget_url(made["id"], widget["id"], data=True)
        same = client_for(head).get(url, {"quarter_a": f"{year}-{quarter}", "quarter_b": "this"}).json()
        assert same["groups"][0] == same["groups"][1]
        refused = client_for(head).get(url, {"quarter_a": "1999-1"})
        assert (
            refused.status_code == 400
            and refused.json()["error"] == "First quarter: choose one of the choices offered."
        )

    def test_the_work_items_carried_over_by_sprint_and_assignee(self, sprints):
        head, project = sprints["head"], sprints["project"]
        first, second = Cycle.objects.get(name="Sprint 1"), Cycle.objects.get(name="Sprint 2")

        def moved(name, old, new, verb="updated"):
            return IssueActivity.objects.create(
                issue=Issue.objects.get(project=project, name=name),
                project=project,
                workspace=project.workspace,
                verb=verb,
                field="cycles",
                old_identifier=old.id if old else None,
                new_identifier=new.id if new else None,
            )

        moved("B", first, second)  # carried over, and so was D
        moved("D", first, second)
        moved("C", first, None, verb="deleted")  # taken out, and put in none: not carried over
        moved("A", second, first)  # back to an earlier sprint: not carried over
        IssueAssignee.objects.create(
            issue=Issue.objects.get(project=project, name="B"),
            assignee=head,
            project=project,
            workspace=project.workspace,
        )
        made = make(head, project=str(project.id))
        widget = add(head, made["id"], kind="sprint_carry", title="Carried", config={"period": "30d"})
        data = value(head, made["id"], widget["id"])
        assert (data["by"], data["stack"], data["total"]) == ("sprint", True, 2)
        assert [(b["label"], b["total"]) for b in data["bars"]] == [("Sprint 1", 2), ("Sprint 2", 0)]
        people = {g["id"]: g["label"] for g in data["groups"]}
        assert str(head.id) in people and all(people.values())
        assert data["bars"][0]["counts"][str(head.id)] >= 1
        assert sum(data["bars"][0]["counts"].values()) >= 2
        assert {(i["name"], i["to"]) for i in data["bars"][0]["items"]} == {("B", "Sprint 2"), ("D", "Sprint 2")}

        combined = client_for(head).get(widget_url(made["id"], widget["id"], data=True), {"split": "none"}).json()
        assert (combined["stack"], combined["groups"]) == (False, [])
        assert "counts" not in combined["bars"][0] and combined["bars"][0]["total"] == 2

    def test_the_lines_of_closed_and_added(self, sprints):
        head = sprints["head"]
        made = make(head, project=str(sprints["project"].id))
        widget = add(head, made["id"], kind="sprint_flow", title="Flow", config={"period": "30d"})
        # B was put in Sprint 1 first, and moved to Sprint 2: it was added to both, as its activity says.
        project, first = sprints["project"], Cycle.objects.get(name="Sprint 1")
        IssueActivity.objects.create(
            issue=Issue.objects.get(project=project, name="B"),
            project=project,
            workspace=project.workspace,
            verb="created",
            field="cycles",
            new_identifier=first.id,
        )
        data = value(head, made["id"], widget["id"])
        assert data["unit"] == "sprint" and data["points"] == ["Sprint 1", "Sprint 2"]
        assert [(s["label"], s["values"]) for s in data["series"]] == [("Closed", [2, 2]), ("Added", [3, 3])]
        # A click on the first point: the work items closed in Sprint 1, and those added to it.
        closed, added = behind(head, made["id"], widget["id"], point=0)["groups"]
        assert (closed["label"], sorted(i["name"] for i in closed["work_items"])) == ("Closed in Sprint 1", ["A", "E"])
        assert (added["label"], sorted(i["name"] for i in added["work_items"])) == (
            "Added to Sprint 1",
            ["A", "B", "E"],
        )
        assert behind(head, made["id"], widget["id"], point=1)["groups"][1]["total"] == 3
        url = widget_url(made["id"], widget["id"], data=True)
        year, quarter = kpis.quarter_of(timezone.now().date())
        both = client_for(head).get(url, {"period": "quarters", "quarter_a": f"{year}-{quarter}"}).json()
        assert [s["label"] for s in both["series"]] == [
            f"Q{quarter} {year} closed",
            f"Q{quarter} {year} added",
            f"Q{quarter} {year} closed",
            f"Q{quarter} {year} added",
        ] or both["series"] == []
        assert all(point.startswith("Sprint ") for point in both["points"])

    def test_two_bars_a_sprint_each_set_to_closed_or_added(self, sprints):
        head = sprints["head"]
        made = make(head, project=str(sprints["project"].id))
        widget = add(head, made["id"], kind="sprint_bars", title="Bars", config={"period": "30d"})
        assert (widget["config"]["first"], widget["config"]["second"]) == ("closed", "added")
        data = value(head, made["id"], widget["id"])
        assert data["kind"] == "sprint_bars" and data["points"] == ["Sprint 1", "Sprint 2"] and data["more"] == 0
        assert [(s["id"], s["label"], s["values"]) for s in data["series"]] == [
            ("closed", "Closed", [2, 2]),
            ("added", "Added", [2, 3]),
        ]
        # The other way round: the first bar is what was added, and the lists behind a sprint follow the bars.
        url = widget_url(made["id"], widget["id"])
        turned = client_for(head).patch(
            url, {"config": {"period": "30d", "first": "added", "second": "closed"}}, format="json"
        )
        assert turned.status_code == 200, turned.json()
        data = value(head, made["id"], widget["id"])
        assert [(s["label"], s["values"]) for s in data["series"]] == [("Added", [2, 3]), ("Closed", [2, 2])]
        added, closed = behind(head, made["id"], widget["id"], point=1)["groups"]
        assert (added["label"], sorted(i["name"] for i in added["work_items"])) == (
            "Added to Sprint 2",
            ["B", "C", "D"],
        )
        assert (closed["label"], sorted(i["name"] for i in closed["work_items"])) == ("Closed in Sprint 2", ["B", "C"])
        beyond = client_for(head).get(url + "items/", {"point": 2})
        assert beyond.status_code == 400
        assert beyond.json()["error"] == "Point: the place of one of the chart's points, counted from 0."
        # Two bars of the same thing say nothing: refused, with the reason, and the widget stays as it was.
        same = client_for(head).patch(
            url, {"config": {"period": "30d", "first": "added", "second": "added"}}, format="json"
        )
        assert same.status_code == 400
        assert same.json()["fields"] == {"second": "Second bar: choose the one the first bar does not show."}
        assert Widget.objects.get(id=widget["id"]).config["second"] == "closed"
        # Two quarters: the sprints of both in one row, each with its quarter, still two bars a sprint.
        year, quarter = kpis.quarter_of(timezone.now().date())
        both = client_for(head).get(url + "data/", {"period": "quarters", "quarter_a": f"{year}-{quarter}"}).json()
        assert all(point.startswith(f"Q{quarter} {year} · Sprint ") for point in both["points"])
        assert [len(s["values"]) for s in both["series"]] == [len(both["points"])] * (2 if both["points"] else 0)

    def test_someone_outside_the_project_sees_no_sprint(self, sprints, company):
        made = make(sprints["head"], project=str(sprints["project"].id))
        widget = add(sprints["head"], made["id"], kind="sprints", title="Sprints", config={"period": "30d"})
        client_for(sprints["head"]).patch(one(made["id"]), {"sharing": "workspace"}, format="json")
        # The instance admin sees the shared dashboard, and is not in its project.
        outsider = company["hr"]
        assert client_for(company["newcomer"]).get(one(made["id"])).status_code == 404
        data = value(outsider, made["id"], widget["id"])
        assert data["groups"][0]["sprints"] == [] and data["hidden_projects"] == 1


@pytest.mark.django_db
class TestMeAndTheTeam:
    def rows(self, someone, jobs, name):
        answer = figures(someone, "team", name=name, project=jobs["project"])
        return answer, {row["days"]: row for row in answer["rows"]}

    def test_my_average_beside_the_teams_for_each_stretch_of_days(self, jobs):
        answer, rows = self.rows(jobs["head"], jobs, "Mine")
        assert [row["label"] for row in answer["rows"]] == ["Last 7 days", "Last 30 days", "Last 60 days"]
        # A (60m) and B (90m) are the handler's, C (120m) the head's; D is not completed.
        assert (rows[7]["mine"], rows[7]["mine_count"], rows[7]["team"], rows[7]["team_count"]) == (120, 1, 90, 3)
        assert rows[30] == {**rows[7], "days": 30, "label": "Last 30 days"}
        # E (30m), completed 40 days ago, counts in the last 60 only.
        assert (rows[60]["mine"], rows[60]["mine_count"], rows[60]["team"], rows[60]["team_count"]) == (120, 1, 75, 4)

    def test_someone_who_is_no_admin_reads_their_own_and_no_team_figure(self, jobs):
        _, rows = self.rows(jobs["handler"], jobs, "The handler's")
        assert (rows[7]["mine"], rows[7]["mine_count"], rows[7]["team"], rows[7]["team_count"]) == (75, 2, None, 0)
        assert (rows[60]["mine"], rows[60]["mine_count"], rows[60]["team"], rows[60]["team_count"]) == (60, 3, None, 0)

    def test_someone_with_none_completed_has_no_figure(self, jobs):
        ProjectMember.objects.create(project=jobs["project"], workspace=jobs["ws"], member=jobs["admin"], role=20)
        _, rows = self.rows(jobs["admin"], jobs, "The admin's")
        assert (rows[60]["mine"], rows[60]["mine_count"], rows[60]["team"]) == (None, 0, 75)

    def test_it_counts_the_dashboards_project_only(self, jobs):
        made = make(jobs["handler"], name="Elsewhere")
        widget = add(jobs["handler"], made["id"], kind="team", title="T", config={"period": "7d", "assignee": "me"})
        assert widget["config"] == {}  # it takes no filters
        other = make_project(jobs, name="Other", identifier="OTH")
        ProjectMember.objects.create(project=other, workspace=jobs["ws"], member=jobs["handler"], role=15)
        client_for(jobs["handler"]).patch(f"{LIST}{made['id']}/", {"project": str(other.id)}, format="json")
        answer = value(jobs["handler"], made["id"], widget["id"])
        assert [(row["mine"], row["team"]) for row in answer["rows"]] == [(None, None)] * 3


@pytest.mark.django_db
class TestEachPersonAndTheTeam:
    def test_a_row_a_person_against_the_team_and_themselves(self, jobs):
        answer = figures(jobs["head"], "people", project=jobs["project"])
        assert [(p["days"], p["label"]) for p in answer["periods"]] == [
            (7, "Last 7 days"),
            (30, "Last 30 days"),
            (90, "Last 90 days"),
        ]
        # A (60m), B (90m) and C (120m) ended in the last 7 days; E (30m), 40 days ago.
        assert [p["team"] for p in answer["periods"]] == [90, 90, 75]
        rows = {row["name"]: {cell["days"]: cell for cell in row["periods"]} for row in answer["people"]}
        assert len(rows) == 2 and answer["more"] == 0
        handler, head = (rows[name] for name in sorted(rows, key=lambda n: rows[n][7]["mine"]))
        assert (handler[7]["mine"], handler[7]["count"], handler[7]["before"]) == (75, 2, None)
        # E is in the 30 days before the last 30, and within the last 90.
        assert (handler[30]["mine"], handler[30]["before"]) == (75, 30)
        assert (handler[90]["mine"], handler[90]["count"], handler[90]["before"]) == (60, 3, None)
        assert (head[7]["mine"], head[7]["count"], head[30]["before"], head[90]["mine"]) == (120, 1, None, 120)

    def test_by_name_and_no_more_than_its_limit(self, jobs):
        made = make(jobs["head"], name="Few", project=str(jobs["project"].id))
        assert add(jobs["head"], made["id"], kind="people", title="P", config={})["config"] == {"limit": 10}
        answer = figures(jobs["head"], "people", {"limit": 5}, name="Five", project=jobs["project"])
        names = [row["name"] for row in answer["people"]]
        assert names == sorted(names, key=str.lower)
        client = client_for(jobs["head"])
        refused = client.post(
            widget_url(made["id"]), {"kind": "people", "title": "P", "config": {"limit": 3}}, format="json"
        )
        assert refused.json()["fields"]["limit"] == "People at most: choose one of 5, 10, 20, 50."

    def test_someone_with_nothing_completed_has_no_row(self, jobs):
        ProjectMember.objects.create(project=jobs["project"], workspace=jobs["ws"], member=jobs["newcomer"], role=15)
        answer = figures(jobs["head"], "people", project=jobs["project"])
        assert len(answer["people"]) == 2


@pytest.mark.django_db
class TestModulesByAssignee:
    def test_each_module_and_each_persons_share_of_it(self, board):
        ws, project = board["ws"], board["project"]
        dropped = State.objects.create(project=project, workspace=ws, name="Dropped", group="cancelled", sequence=3)
        intake = Module.objects.create(name="Intake", project=project, workspace=ws)
        Module.objects.create(name="Empty", project=project, workspace=ws)
        Module.objects.create(name="Old", project=project, workspace=ws, archived_at=timezone.now())
        closed = Issue.objects.get(name="Closed")
        both = Issue.objects.create(name="Both", project=project, workspace=ws, state=closed.state)
        gone = Issue.objects.create(name="Gone", project=project, workspace=ws, state=dropped)
        for issue, who in ((closed, "handler"), (both, "handler"), (both, "head"), (gone, "head")):
            IssueAssignee.objects.create(issue=issue, assignee=board[who], project=project, workspace=ws)
        for name in ("Late", "Guest's", "Closed", "Both", "Gone", "Archived"):
            ModuleIssue.objects.create(
                module=intake, issue=Issue.all_objects.get(name=name), project=project, workspace=ws
            )

        answer = figures(board["head"], "modules", project=project)
        empty, module = answer["modules"]
        assert (empty["name"], empty["total"], empty["percent"], empty["people"]) == ("Empty", 0, None, [])
        # Late (Hugo's, open), Guest's (nobody's, open), Closed (Hugo's) and Both (Hugo's and Lena's) count; the
        # cancelled and the archived ones do not. Both counts once for the module and for each of its two people.
        assert (module["name"], module["total"], module["completed"], module["percent"]) == ("Intake", 4, 2, 50)
        assert [(p["name"], p["total"], p["completed"], p["percent"]) for p in module["people"]] == [
            ("Handler", 3, 2, 67),
            ("Head", 1, 1, 100),
            ("Unassigned", 1, 0, 0),
        ]
        assert module["people"][-1]["id"] is None and answer["more"] == 0
        assert answer["notes"] == ["Cancelled work items are not counted.", widgets.TWICE]

    def test_no_more_than_its_limit_and_only_the_viewers_work_items(self, board):
        project = board["project"]
        for name in ("A", "B", "C", "D", "E", "F"):
            Module.objects.create(name=name, project=project, workspace=board["ws"])
        made = make(board["head"], name="Few", project=str(project.id))
        assert add(board["head"], made["id"], kind="modules", title="M", config={})["config"]["limit"] == 20
        answer = figures(board["head"], "modules", {"limit": 5}, name="Five", project=project)
        assert [m["name"] for m in answer["modules"]] == ["A", "B", "C", "D", "E"] and answer["more"] == 1
        # A guest who sees only their own work items in Plane counts only those.
        module = Module.objects.get(name="A")
        for name in ("Late", "Guest's"):
            ModuleIssue.objects.create(
                module=module, issue=Issue.objects.get(name=name), project=project, workspace=board["ws"]
            )
        project.guest_view_all_features = False
        project.save()
        seen = figures(board["hr"], "modules", name="Guest", project=project)["modules"][0]
        assert (seen["name"], seen["total"]) == ("A", 1)
        assert figures(board["head"], "modules", name="Head", project=project)["modules"][0]["total"] == 2
