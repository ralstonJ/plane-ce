# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Individual goals marked from work items (kpi_measures.py)."""

import datetime

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext

from plane.db.models import Issue, IssueAssignee, IssueLabel, Label, Module, ModuleIssue, State
from plane.teamos import kpi_measures, kpis
from plane.teamos.models import Field, FieldOption, FieldValue, Kpi, KpiScore
from plane.teamos.permissions import workspace_today
from plane.teamos.rolemap import RoleMap

from .harbour import client_for
from .test_kpis import BASE, form, give, person_id, score, scores_url  # noqa: F401 (form is a fixture)

UTC = datetime.timezone.utc


@pytest.fixture
def work(form, claims, monkeypatch):  # noqa: F811
    """The Claims project in this quarter. Hugo (handler) is assigned four work items due in it: "Early" and
    "Prompt" completed by their date, "Late" completed the day after it, "Open" not completed; "Dropped" is
    cancelled and "Old" was due a year ago. "Open" carries the label Bug. Each has the fields Owner (text),
    Kind (choice: Claim, Complaint), Cost (number), Began and Ended (date-times)."""
    ws, project = claims["ws"], claims["project"]
    year, quarter = kpis.quarter_of(workspace_today(ws))
    first, last = kpi_measures.quarter_days(year, quarter)
    # The figures are read on the quarter's last day, whatever day the tests run: every due date has passed.
    monkeypatch.setattr(kpi_measures, "workspace_today", lambda workspace: last)
    done = State.objects.create(project=project, workspace=ws, name="Done", group="completed", sequence=2)
    dropped = State.objects.create(project=project, workspace=ws, name="Dropped", group="cancelled", sequence=3)
    fields = {
        key: Field.objects.create(workspace=ws, key=key, label=key.capitalize(), type=kind)
        for key, kind in (
            ("owner", "text"),
            ("kind", "choice"),
            ("cost", "number"),
            ("began", "datetime"),
            ("ended", "datetime"),
        )
    }
    kinds = {
        name: FieldOption.objects.create(field=fields["kind"], label=name, position=n)
        for n, name in enumerate(("Claim", "Complaint"))
    }
    noon = lambda day: datetime.datetime.combine(day, datetime.time(12), tzinfo=UTC)  # noqa: E731

    def item(name, due, state=None, completed=None, owner="handler@example.com", kind="Claim", cost=10, hours=2):
        made = Issue.objects.create(
            name=name, project=project, workspace=ws, state=state or claims["todo"], target_date=due
        )
        Issue.all_objects.filter(id=made.id).update(completed_at=noon(completed) if completed else None)
        IssueAssignee.objects.create(issue=made, assignee=claims["handler"], project=project, workspace=ws)
        values = {
            "owner": {"value_text": owner},
            "kind": {"value_option": kinds[kind]},
            "cost": {"value_number": cost},
            "began": {"value_datetime": noon(due)},
            "ended": {"value_datetime": noon(due) + datetime.timedelta(hours=hours)},
        }
        for key, value in values.items():
            FieldValue.objects.create(workspace=ws, issue=made, field=fields[key], **value)
        return made

    day = datetime.timedelta(days=1)
    items = {
        "Early": item("Early", first + 2 * day, done, first + day, owner="Hugo, Lena"),
        "Prompt": item("Prompt", first + 2 * day, done, first + 2 * day, cost=20, hours=4),
        "Late": item("Late", first, done, first + day, kind="Complaint", owner="Nobody Known"),
        "Open": item("Open", first + 3 * day, cost=30),
        "Dropped": item("Dropped", first + day, dropped),
        "Old": item("Old", first - 365 * day, done, first - 365 * day),
    }
    bug = Label.objects.create(project=project, workspace=ws, name="Bug")
    IssueLabel.objects.create(issue=items["Open"], label=bug, project=project, workspace=ws)
    return {"items": items, "quarter": (year, quarter), **form, **claims}


def measured(work, name, expect=200, **measure):
    """Lena makes an individual goal of the form measured from the Claims project."""
    body = {"project_id": str(work["project"].id), "measure": {"met": 50, **measure}}
    answer = client_for(work["head"]).patch(f"{BASE}items/{work['kpi'][name]}/", body, format="json")
    assert answer.status_code == expect, answer.json()
    return answer.json()


def card(work, someone="handler"):
    answer = client_for(work[someone]).get(scores_url(work, "handler"))
    assert answer.status_code == 200, answer.json()
    return {row["name"]: row for row in answer.json()["rows"]}, answer.json()


def preview(work, **measure):
    body = {"project_id": str(work["project"].id), "measure": {"met": 1, **measure}}
    answer = client_for(work["head"]).post(f"{BASE}measure-preview/", body, format="json")
    assert answer.status_code == 200, answer.json()
    return answer.json()


@pytest.mark.django_db
class TestMeasuredGoals:
    @pytest.mark.contract
    def test_a_goal_is_marked_from_the_work_items_of_a_project(self, work):
        """Completed by the due date: 2 of Hugo's 4 this quarter. Cancelled and last year's are not counted."""
        saved = measured(work, "On time", figure="on_time", exceeded=75)
        on_time = next(k for k in saved["kpis"] if k["name"] == "On time")
        assert on_time["project"]["name"] == "Claims"
        assert on_time["how"] == "Claims · percent completed by the due date · met at at least 50%, exceeded at 75%"
        rows, whole = card(work)
        assert (rows["On time"]["figure"], rows["On time"]["mark"], rows["On time"]["measured"]) == (
            "2 of 4 · 50%",
            "met",
            True,
        )
        # Only the goal that is counted has a mark: the total is its points.
        assert (whole["total"], whole["mark"], whole["scored"]) == (1.0, "met", 1)
        refused = score(work["head"], work, "handler", 400, scores=[{"kpi_id": work["kpi"]["On time"], "mark": "met"}])
        assert refused["error"] == '"On time" is marked from work items: it is not marked by hand.'
        # A goal marked by hand sits beside it.
        whole = give(work, quality="exceeded")
        assert (whole["total"], whole["scored"]) == (1.38, 2)
        measured(work, "On time", figure="completed", exceeded=75)
        assert card(work)[0]["On time"]["figure"] == "3 of 4 · 75%" and card(work)[0]["On time"]["mark"] == "exceeded"
        # Marked by hand again: the measure goes.
        back = client_for(work["head"]).patch(
            f"{BASE}items/{work['kpi']['On time']}/", {"measure": None}, format="json"
        )
        assert next(k for k in back.json()["kpis"] if k["name"] == "On time")["how"] == "By hand"

    def test_a_goal_counted_for_everyone_is_the_teams_figure(self, work):
        """Counts for everyone: each person with the goal has the figure of every work item that counts, whoever
        it is assigned to or names. Nothing is unmatched, and the preview shows the one figure."""
        measured(work, "On time", who="everyone", figure="count", met=3, exceeded=4)
        IssueAssignee.objects.filter(issue=work["items"]["Early"]).delete()
        rows, _ = card(work)
        assert (rows["On time"]["figure"], rows["On time"]["mark"]) == ("4 work items", "exceeded")
        seen = preview(work, who="everyone", figure="count")
        assert (seen["counted"], seen["unmatched"]) == (4, 0)
        assert [(row["full_name"], row["figure"]) for row in seen["rows"]] == [
            ("Everyone with this goal", "4 work items")
        ]
        behind = client_for(work["head"]).get(
            f"{BASE}people/{person_id(work, 'handler')}/work-items/?kpi={work['kpi']['On time']}"
        )
        assert behind.status_code == 200 and len(behind.json()["work_items"]) == 4, behind.json()

    def test_work_that_is_not_due_yet_is_left_out(self, work, monkeypatch):
        """Two days into the quarter "Open" is due tomorrow: it is neither on time nor late, so 2 of 3. Before
        anything is due or completed there is nothing to count, and no mark."""
        first, _ = kpi_measures.quarter_days(*work["quarter"])
        monkeypatch.setattr(kpi_measures, "workspace_today", lambda workspace: first + datetime.timedelta(days=2))
        measured(work, "On time", figure="on_time")
        rows, _ = card(work)
        assert (rows["On time"]["figure"], rows["On time"]["mark"]) == ("2 of 3 · 66.7%", "met")
        behind = f"{BASE}people/{person_id(work, 'handler')}/work-items/?kpi={work['kpi']['On time']}"
        opened = client_for(work["handler"]).get(behind).json()["work_items"][0]
        assert (opened["name"], opened["counts"], opened["why"]) == ("Open", None, "Not due yet: left out")
        only = [{"on": "state", "value": "unstarted"}]
        measured(work, "On time", figure="on_time", where=only)
        rows, whole = card(work)
        assert (rows["On time"]["figure"], rows["On time"]["mark"], whole["total"]) == ("Nothing due yet", None, None)

    def test_marks_given_by_hand_go_when_a_goal_becomes_measured(self, work):
        give(work, on_time="exceeded")
        assert KpiScore.objects.filter(kpi_id=work["kpi"]["On time"]).count() == 1
        measured(work, "On time", figure="count")
        assert not KpiScore.objects.filter(kpi_id=work["kpi"]["On time"]).exists()

    def test_a_share_at_most_and_conditions(self, work):
        """Bugs: 1 of Hugo's 4 carries the label, 25%. At most 25 is met; at most 10 is not."""
        bug = {"on": "label", "how": "is", "value": "bug"}
        measured(work, "Quality", figure="matching", match=bug, direction="at_most", met=25, exceeded=0)
        rows, _ = card(work)
        assert (rows["Quality"]["figure"], rows["Quality"]["mark"]) == ("1 of 4 · 25%", "met")
        measured(work, "Quality", figure="matching", match=bug, direction="at_most", met=10)
        assert card(work)[0]["Quality"]["mark"] == "not_met"
        # Only the claims: "Late" is a complaint, so 3 are counted and all the rest holds.
        only = [{"on": "field:kind", "how": "is", "value": "Claim"}, {"on": "state", "value": "completed"}]
        measured(work, "Quality", figure="count", where=only, met=2, exceeded=3)
        rows, _ = card(work)
        assert (rows["Quality"]["figure"], rows["Quality"]["mark"]) == ("2 work items", "met")
        contains = [{"on": "field:owner", "how": "contains", "value": "LENA"}]
        measured(work, "Quality", figure="count", where=contains, met=2)
        assert card(work)[0]["Quality"]["figure"] == "1 work item" and card(work)[0]["Quality"]["mark"] == "not_met"

    def test_work_items_are_counted_by_their_module(self, work):
        """ "Early" and "Open" are in the module Onboarding, "Late" in Renewals: a condition on the module counts
        only those, by its name or a part of it."""
        ws, project = work["ws"], work["project"]
        modules = {
            name: Module.objects.create(project=project, workspace=ws, name=name) for name in ("Onboarding", "Renewals")
        }
        for item, module in (("Early", "Onboarding"), ("Open", "Onboarding"), ("Late", "Renewals")):
            ModuleIssue.objects.create(issue=work["items"][item], module=modules[module], project=project, workspace=ws)
        offered = client_for(work["head"]).get(f"{BASE}measure-fields/?project={project.id}").json()
        assert offered["modules"] == ["Onboarding", "Renewals"]
        measured(work, "Quality", figure="count", where=[{"on": "module", "how": "is", "value": "onboarding"}], met=2)
        rows, _ = card(work)
        assert (rows["Quality"]["figure"], rows["Quality"]["mark"]) == ("2 work items", "met")
        measured(work, "Quality", figure="count", where=[{"on": "module", "how": "contains", "value": "renew"}], met=2)
        assert card(work)[0]["Quality"]["figure"] == "1 work item"
        in_module = {"on": "module", "how": "is", "value": "Onboarding"}
        measured(work, "Quality", figure="matching", match=in_module, met=50)
        assert card(work)[0]["Quality"]["figure"] == "2 of 4 · 50%"

    def test_averages(self, work):
        measured(work, "Service", figure="average", field="cost", direction="at_most", met=20)
        rows, _ = card(work)
        assert (rows["Service"]["figure"], rows["Service"]["mark"]) == ("17.5 on average over 4", "met")
        measured(work, "Service", figure="hours", start="began", end="ended", direction="at_most", met=2)
        rows, _ = card(work)
        assert (rows["Service"]["figure"], rows["Service"]["mark"]) == ("2.5 h on average over 4", "not_met")
        said = measured(work, "Service", figure="minutes", start="began", end="ended", direction="at_most", met=150)
        assert "average minutes between two date-times · met at at most 150 min" in str(said)
        rows, _ = card(work)
        assert (rows["Service"]["figure"], rows["Service"]["mark"]) == ("150 min on average over 4", "met")

    @pytest.mark.contract
    def test_a_field_names_the_person_by_email_or_name(self, work):
        """Owner holds an email, names, or nobody the org chart knows. Dated by the day it was completed."""
        seen = preview(work, who="field:owner", figure="count", dated="completed", exceeded=2)
        assert seen["label"].startswith("Q") and (seen["counted"], seen["unmatched"]) == (3, 1)
        assert [(r["full_name"], r["figure"], r["mark"]) for r in seen["rows"]] == [
            ("Hugo", "2 work items", "exceeded"),
            ("Lena", "1 work item", "met"),
        ]
        # The assignee is Hugo's login on every one of them.
        mine = preview(work, figure="count")
        assert [(r["full_name"], r["figure"]) for r in mine["rows"]] == [("Hugo", "4 work items")]
        assert mine["unmatched"] == 0
        later = preview(work, figure="count", dated="field:began")
        assert later["counted"] == 4
        assert client_for(work["handler"]).post(f"{BASE}measure-preview/", {}, format="json").status_code == 403

    def test_what_a_measure_may_be(self, work):
        for measure, said in (
            ({"figure": "speed"}, "Measure: choose what is counted."),
            ({"figure": "count", "who": "field:nope"}, "Counts for: choose a field of this project."),
            ({"figure": "count", "who": "field:cost"}, 'Counts for: "Cost" is not a text or person field.'),
            ({"figure": "average", "field": "owner"}, 'Average of: "Owner" is not a number field.'),
            ({"figure": "completed", "met": 101}, "A percent is from 0 to 100."),
            (
                {"figure": "count", "met": 5, "exceeded": 4},
                "Exceeded at: more than what the goal is met at, or the same.",
            ),
            (
                {"figure": "count", "where": [{"on": "state", "value": "cancelled"}]},
                "Condition 1: a state is one of Backlog, Not started, In progress, Completed.",
            ),
            ({"figure": "matching"}, "Matching must be an object with on, how and value."),
        ):
            assert measured(work, "On time", 400, **measure)["error"] == said
        answer = client_for(work["head"]).patch(
            f"{BASE}items/{work['kpi']['On time']}/", {"measure": {"figure": "count", "met": 1}}, format="json"
        )
        said = "Project: choose a project you are a member of, whose work items mark this goal."
        assert answer.json()["error"] == said
        assert Kpi.objects.get(id=work["kpi"]["On time"]).measure is None

    def test_the_fields_of_a_project_and_the_work_items_behind_a_mark(self, work):
        offered = client_for(work["head"]).get(f"{BASE}measure-fields/").json()
        assert [p["name"] for p in offered["projects"]] == ["Claims"] and "fields" not in offered
        # Only who changes goals reads what a project holds.
        assert client_for(work["handler"]).get(f"{BASE}measure-fields/").status_code == 403
        offered = client_for(work["head"]).get(f"{BASE}measure-fields/?project={work['project'].id}").json()
        assert [(f["key"], f["type"]) for f in offered["fields"]] == [
            ("began", "datetime"),
            ("cost", "number"),
            ("ended", "datetime"),
            ("kind", "choice"),
            ("owner", "text"),
        ]
        assert offered["fields"][3]["options"] == ["Claim", "Complaint"] and "Bug" in offered["labels"]
        assert offered["figures"]["on_time"] == "Percent completed by the due date"

        measured(work, "On time", figure="on_time")
        behind = f"{BASE}people/{person_id(work, 'handler')}/work-items/?kpi={work['kpi']['On time']}"
        answer = client_for(work["handler"]).get(behind)
        assert answer.status_code == 200, answer.json()
        assert [(w["name"], w["counts"], w["why"]) for w in answer.json()["work_items"]] == [
            ("Open", False, "Overdue: not completed"),
            ("Late", False, "Completed after the due date"),
            ("Prompt", True, "Completed on time"),
            ("Early", True, "Completed on time"),
        ]
        late = answer.json()["work_items"][1]
        assert late["due"] < late["completed"] and answer.json()["work_items"][0]["completed"] is None
        assert answer.json()["work_items"][0]["key"].startswith("CLM-")
        # The newcomer is no admin, and these are not their own.
        assert client_for(work["newcomer"]).get(behind).status_code == 403
        by_hand = f"{BASE}people/{person_id(work, 'handler')}/work-items/?kpi={work['kpi']['Service']}"
        assert client_for(work["handler"]).get(by_hand).json()["error"] == (
            "This goal is marked by hand: no work items are counted for it."
        )

    def test_the_goals_tab_counts_the_people_with_each_mark(self, work):
        measured(work, "On time", figure="on_time")
        give(work, quality="exceeded")
        seen = client_for(work["handler"]).get("/api/teamos/workspaces/harbour/goals/").json()["marked"]
        assert seen["quarter"].startswith("Q") and seen["marks"]["not_met"] == "Not met"
        # Hugo reads his own marks alone: he is the one person of each goal, by name, with his mark.
        hugo = seen["kpis"][work["kpi"]["On time"]]["people"][0]["id"]
        for goal, mark in (("On time", "met"), ("Quality", "exceeded"), ("Service", None)):
            counts = {key: int(key == mark) for key in ("not_met", "met", "exceeded")}
            people = [{"id": hugo, "name": "Hugo", "mark": mark}]
            state = "on_track" if mark else "no_marks"
            assert seen["kpis"][work["kpi"][goal]] == {**counts, "people": people, "state": state}
        # Under the company goal he is there once, with the mark of his goals under it together.
        assert seen["states"]["on_track"] == "On track"
        (going,) = seen["goals"].values()
        assert going["state"] == "on_track" and [p["name"] for p in going["people"]] == ["Hugo"]
        assert going["people"][0]["mark"] in ("met", "exceeded")
        # An admin has everyone who holds a goal.
        everyone = client_for(work["admin"]).get("/api/teamos/workspaces/harbour/goals/").json()["marked"]
        assert len(next(iter(everyone["goals"].values()))["people"]) >= 1


@pytest.mark.django_db
def test_a_new_goal_of_a_role_is_marked_from_work_items_from_the_start(work):
    body = {
        "name": "Throughput",
        "group_id": work["care"],
        "role_id": str(work["handler_role"].id),
        "project_id": str(work["project"].id),
        "measure": {"figure": "count", "met": 2},
    }
    answer = client_for(work["head"]).post(f"{BASE}items/", body, format="json")
    assert answer.status_code == 201, answer.json()
    made = Kpi.objects.get(workspace=work["ws"], name="Throughput")
    assert made.project_id == work["project"].id and made.measure["figure"] == "count"


@pytest.mark.django_db
class TestSharingTheWorkItems:
    def test_the_goals_of_a_project_read_its_work_items_once(self, work):
        """Goals dated alike share one reading, with the same figures as each counted by itself."""
        ws, project = work["ws"], work["project"]
        year, quarter = kpis.quarter_of(workspace_today(ws))
        rolemap = RoleMap.load(ws.id, workspace_today(ws))
        base = {"who": "assignee", "where": [], "direction": "at_least", "met": 1, "exceeded": None}
        bug = {"on": "label", "how": "is", "value": "bug"}
        measures = [
            {**base, "dated": "field:began", "figure": "count"},
            {**base, "dated": "field:began", "figure": "average", "field": "cost"},
            {**base, "dated": "field:began", "figure": "hours", "start": "began", "end": "ended"},
            {**base, "dated": "field:began", "figure": "matching", "match": bug, "who": "field:owner"},
        ]
        goals = [Kpi(project=project, measure=measure) for measure in measures]
        shared = {}
        with CaptureQueriesContext(connection) as queries:
            together = [kpi_measures.counting(ws, rolemap, goal, year, quarter, shared) for goal in goals]
        assert sum('"issues"."name"' in q["sql"] for q in queries) == 1
        # The quarter is asked of the database: "Old", of a year ago, is not read.
        assert "Old" not in [row["name"] for row in shared[(project.id, "field:began")].rows]
        for goal, found in zip(goals, together):
            alone = kpi_measures.counting(ws, rolemap, goal, year, quarter)
            assert found.by_person and found.counted == alone.counted
            assert [found.result(p) for p in found.by_person] == [alone.result(p) for p in alone.by_person]
