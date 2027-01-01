# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""The company's goals, the work items linked to them and the roles involved (goals.py)."""

import pytest

from plane.db.models import Issue, IssueAssignee, State
from plane.teamos.models import Audit, GoalWorkItem

from .harbour import client_for, make_workspace_admin

BASE = "/api/teamos/workspaces/harbour/"


def link_url(work, name):
    return f"{BASE}projects/{work['project'].id}/work-items/{work['items'][name].id}/goal/"


def link(someone, work, name, goal="goal", expect=200):
    body = {"goal_id": work[goal] if goal else None}
    answer = client_for(someone).put(link_url(work, name), body, format="json")
    assert answer.status_code == expect, answer.json()
    return answer.json()


def goals(someone):
    answer = client_for(someone).get(f"{BASE}goals/")
    assert answer.status_code == 200, answer.json()
    return answer.json()


def the_goal(someone, work, goal="goal"):
    return next(g for g in goals(someone)["goals"] if g["id"] == work[goal])


@pytest.fixture
def work(claims):
    """Lena (head, an admin of the workspace here) made the goals "Faster claims" (due 2027-03-31) and "Happier
    customers". The Claims project has four work items: "Open" (Lena's, assigned to Hugo, the handler), "Done"
    (Lena's, assigned to Hugo, completed), "Dropped" (Hugo's, cancelled) and "Admin's" (made by the workspace's
    admin, who is not in the org chart, assigned to nobody)."""
    ws, project = claims["ws"], claims["project"]
    make_workspace_admin(ws, claims["head"])
    done = State.objects.create(project=project, workspace=ws, name="Done", group="completed", sequence=2)
    dropped = State.objects.create(project=project, workspace=ws, name="Dropped", group="cancelled", sequence=3)

    def item(name, by, state=None, assignee=None):
        made = Issue.objects.create(name=name, project=project, workspace=ws, state=state or claims["todo"])
        Issue.all_objects.filter(id=made.id).update(created_by=by)
        if assignee:
            IssueAssignee.objects.create(issue=made, assignee=assignee, project=project, workspace=ws)
        return made

    items = {
        "Open": item("Open", claims["head"], assignee=claims["handler"]),
        "Done": item("Done", claims["head"], state=done, assignee=claims["handler"]),
        "Dropped": item("Dropped", claims["handler"], state=dropped),
        "Admin's": item("Admin's", claims["admin"]),
    }
    head = client_for(claims["head"])
    made = head.post(
        f"{BASE}kpis/goals/",
        {"name": "Faster claims", "description": "Settle sooner", "target_date": "2027-03-31"},
        format="json",
    )
    assert made.status_code == 201, made.json()
    made = head.post(f"{BASE}kpis/goals/", {"name": "Happier customers"}, format="json")
    ids = {g["name"]: g["id"] for g in made.json()["goals"]}
    return {"items": items, "goal": ids["Faster claims"], "other": ids["Happier customers"], "done": done, **claims}


@pytest.mark.django_db
class TestGoals:
    @pytest.mark.contract
    def test_a_goal_has_a_description_a_date_and_starts_open(self, work):
        goal = the_goal(work["handler"], work)
        assert goal["description"] == "Settle sooner" and goal["target_date"] == "2027-03-31"
        assert goal["status"] == "open" and goal["status_label"] == "Open"
        assert goal["progress"] == {"total": 0, "completed": 0, "percent": None, "hidden": 0}
        assert goal["roles"] == [] and goal["groups"] == []
        listed = goals(work["handler"])
        assert listed["can_edit"] is False and goals(work["head"])["can_edit"] is True
        # Open goals with a date come first.
        assert [g["name"] for g in listed["goals"]] == ["Faster claims", "Happier customers"]
        refused = client_for(work["head"]).patch(
            f"{BASE}kpis/goals/{work['goal']}/", {"target_date": "soon"}, format="json"
        )
        assert refused.status_code == 400
        assert refused.json()["error"] == "Target date: a date as 2026-12-31, or nothing."

    def test_a_work_item_is_linked_by_whoever_may_change_it(self, work):
        said = link(work["handler"], work, "Open")
        assert said["goal"]["name"] == "Faster claims" and said["can_edit"] is True
        assert [g["name"] for g in said["goals"]] == ["Faster claims", "Happier customers"]
        assert Audit.objects.filter(action="goal_changed").get().summary == 'Linked CLM-1 to the goal "Faster claims"'
        # Harper is a guest of the project and did not create it. In a project that shows guests everything she
        # reads the link and may not change it; in any other she does not see the work item (test_guest_reads.py).
        work["project"].guest_view_all_features = True
        work["project"].save(update_fields=["guest_view_all_features"])
        read = client_for(work["hr"]).get(link_url(work, "Open")).json()
        assert read["goal"]["name"] == "Faster claims" and read["can_edit"] is False
        refused = link(work["hr"], work, "Open", goal="other", expect=403)
        assert "changes its fields" in refused["error"]
        # A work item has one goal: linking it to another moves it; null takes it off.
        assert link(work["handler"], work, "Open", goal="other")["goal"]["name"] == "Happier customers"
        assert GoalWorkItem.objects.count() == 1
        assert link(work["handler"], work, "Open", goal=None)["goal"] is None
        assert GoalWorkItem.objects.count() == 0
        gone = client_for(work["handler"]).put(
            link_url(work, "Open"), {"goal_id": "00000000-0000-0000-0000-000000000000"}, format="json"
        )
        assert gone.status_code == 400
        assert gone.json()["error"] == "Goal: this goal is not in the workspace, or it was removed."

    def test_progress_counts_what_is_not_cancelled(self, work):
        for name in ("Open", "Done", "Dropped"):
            link(work["head"], work, name)
        assert the_goal(work["head"], work)["progress"] == {"total": 2, "completed": 1, "percent": 50, "hidden": 0}
        Issue.objects.filter(id=work["items"]["Open"].id).update(state=work["done"])
        assert the_goal(work["head"], work)["progress"]["percent"] == 100
        # The workspace's admin is not in the project: its work items are counted as hidden, never named.
        seen = the_goal(work["admin"], work)
        assert seen["progress"] == {"total": 0, "completed": 0, "percent": None, "hidden": 3}
        assert seen["roles"] == []
        one = client_for(work["admin"]).get(f"{BASE}goals/{work['goal']}/").json()
        assert one["work_items"] == []

    def test_the_roles_involved_are_the_assignees_and_the_creators(self, work):
        for name in ("Open", "Done", "Dropped", "Admin's"):
            link(work["head"], work, name)
        roles = the_goal(work["head"], work)["roles"]
        by_name = {role["name"]: role for role in roles}
        handler = by_name[work["handler_role"].name]
        # Hugo is assigned two; the cancelled one he created is not counted.
        assert (handler["people"], handler["names"], handler["work_items"], handler["completed"]) == (
            1,
            ["Hugo"],
            2,
            1,
        )
        assert handler["assignee"] is True and handler["creator"] is False
        head = by_name[work["head_role"].name]
        assert (head["work_items"], head["completed"], head["assignee"], head["creator"]) == (2, 1, False, True)
        # Someone who is not in the org chart is one row, last.
        assert roles[-1]["name"] == "Not in the org chart" and roles[-1]["id"] is None
        assert roles[-1]["work_items"] == 1 and roles[-1]["names"] == []

    def test_one_goal_lists_its_work_items(self, work):
        link(work["head"], work, "Open")
        link(work["head"], work, "Done")
        one = client_for(work["handler"]).get(f"{BASE}goals/{work['goal']}/").json()
        assert [(w["key"], w["name"], w["group"], w["assignees"]) for w in one["work_items"]] == [
            ("CLM-1", "Open", "unstarted", ["Hugo"]),
            ("CLM-2", "Done", "completed", ["Hugo"]),
        ]
        assert one["goal"]["progress"]["percent"] == 50 and one["more"] == 0

    def test_an_admin_says_whether_it_was_achieved(self, work):
        url = f"{BASE}goals/{work['goal']}/status/"
        refused = client_for(work["handler"]).put(url, {"status": "achieved"}, format="json")
        assert refused.status_code == 403
        assert refused.json()["error"] == "Only the instance admin or an admin of the workspace changes goals."
        wrong = client_for(work["head"]).put(url, {"status": "done"}, format="json")
        assert wrong.status_code == 400
        assert wrong.json()["error"] == "Status: choose one of open, achieved, missed."
        said = client_for(work["head"]).put(url, {"status": "achieved", "note": "Two weeks early"}, format="json")
        assert said.status_code == 200, said.json()
        goal = said.json()["goal"]
        assert (goal["status"], goal["status_label"], goal["status_note"]) == (
            "achieved",
            "Achieved",
            "Two weeks early",
        )
        assert goal["status_by"] and goal["status_at"]
        assert Audit.objects.filter(action="goal_status_changed").count() == 1
        # An achieved goal goes after the open ones, and is no longer offered on a work item.
        assert [g["name"] for g in goals(work["head"])["goals"]] == ["Happier customers", "Faster claims"]
        offered = client_for(work["head"]).get(link_url(work, "Open")).json()["goals"]
        assert [g["name"] for g in offered] == ["Happier customers"]
        assert client_for(work["admin"]).put(url, {"status": "open"}, format="json").status_code == 200

    def test_a_goal_with_work_items_is_not_removed(self, work):
        link(work["head"], work, "Open")
        refused = client_for(work["head"]).delete(f"{BASE}kpis/goals/{work['goal']}/")
        assert refused.status_code == 409
        assert refused.json()["error"] == (
            'The company goal "Faster claims" still has 1 work item(s) linked to it. Take them off it first.'
        )
        link(work["head"], work, "Open", goal=None)
        assert client_for(work["head"]).delete(f"{BASE}kpis/goals/{work['goal']}/").status_code == 200

    def test_the_goals_widget(self, work):
        link(work["head"], work, "Done")
        head = client_for(work["head"])
        board = head.post(f"{BASE}dashboards/", {"name": "Goals"}, format="json").json()["dashboard"]
        made = head.post(f"{BASE}dashboards/{board['id']}/widgets/", {"kind": "goals", "title": "Goals"}, format="json")
        assert made.status_code == 201, made.json()
        widget = made.json()["widget"]
        assert widget["config"]["show"] == "open" and (widget["width"], widget["height"]) == (12, 2)
        data_url = f"{BASE}dashboards/{board['id']}/widgets/{widget['id']}/data/"
        data = head.get(data_url).json()
        assert [(g["name"], g["progress"]["percent"]) for g in data["goals"]] == [
            ("Faster claims", 100),
            ("Happier customers", None),
        ]
        head.put(f"{BASE}goals/{work['goal']}/status/", {"status": "achieved"}, format="json")
        assert [g["name"] for g in head.get(data_url).json()["goals"]] == ["Happier customers"]


@pytest.mark.django_db
def test_a_new_work_item_is_given_its_company_goal(work):
    from .test_work_items import create

    made = create(work, name="Fresh", teamos={"goal_id": str(work["goal"])})
    assert made.status_code == 201, made.json()
    link_ = GoalWorkItem.objects.get(issue_id=made.json()["id"])
    assert str(link_.goal_id) == str(work["goal"]) and link_.linked_by == work["handler"]
    assert Audit.objects.filter(action="goal_changed").get().summary.endswith('to the goal "Faster claims"')
    # Without one it is created with no goal; a goal that is not there is refused, and nothing is created.
    assert create(work, name="Plain").status_code == 201
    for wrong in ("nonsense", "00000000-0000-0000-0000-000000000000"):
        refused = create(work, name="Wrong", teamos={"goal_id": wrong})
        assert refused.status_code == 400 and refused.json()["error"].startswith("Company goal:"), refused.json()
    assert GoalWorkItem.objects.count() == 1


@pytest.mark.django_db
def test_a_goal_that_is_closed_takes_no_more_work_items(work):
    link(work["handler"], work, "Open")
    client_for(work["head"]).put(f"{BASE}goals/{work['goal']}/status/", {"status": "achieved"}, format="json")
    refused = link(work["handler"], work, "Done", expect=400)
    assert refused["error"] == 'Company goal: "Faster claims" is no longer open. Choose an open goal.'
    # The work item that has it keeps it, and may still be taken off.
    assert link(work["handler"], work, "Open")["goal"]["name"] == "Faster claims"
    assert link(work["handler"], work, "Open", goal=None)["goal"] is None
