# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""The company's goals and the work done for them (ADR 0031).

A goal is one of the company goals department goals are under (kpis.py). Work items are linked to it, at most one goal a
work item, and the goal shows how far it is from them: of its linked work items that are not cancelled, how many
are completed. Whether it was achieved is said by hand, by the instance admin or an admin of the workspace, with a
note: nothing marks it by itself.

The roles involved are the org chart roles of the people its work items are assigned to and of whoever created
them. Everything is counted for whoever is looking, by the dashboards' rule (widgets.visible_work_items): a linked
work item they could not open in Plane is counted as hidden, never named.

Who changes what: the instance admin or an admin adds and changes goals and their status (kpis.Seat); whoever may
change a work item's fields links it to a goal or takes it off (work_items.require_edit).
"""

import datetime

from django.db import transaction
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response

from . import kpi_widgets  # noqa: F401  (its kinds go before the Goals kind in widgets.KINDS)
from . import work_items
from .errors import TeamosError
from .field_values import person_name
from .kpis import (
    MARK_KEYS,
    MARKS,
    Forms,
    Results,
    departments_of,
    mark_of,
    one_at_a_time,
    one_of_ours,
    quarter_in,
    quarter_label,
    quarter_of,
    seat_of,
    text_in,
    total_of,
)
from .models import GoalStatus, GoalWorkItem, KpiGoal, KpiGroup
from .permissions import workspace_today
from .plane import Issue, IssueAssignee
from .structure import body_of, id_in, invalid
from .views import WorkspaceEndpoint
from .widgets import Kind, Option, register, visible_work_items

STATUS_WORDS = {"open": "Open", "achieved": "Achieved", "missed": "Missed"}
NOT_IN_CHART = "Not in the org chart"
SHOWN = 200  # the linked work items one goal lists


# ---- counting ---------------------------------------------------------------------------------------------
class Work:
    """The work items linked to some goals, as whoever is looking may read them."""

    def __init__(self, access, goal_ids):
        self.access = access
        links = list(
            GoalWorkItem.objects.filter(workspace=access.workspace, goal_id__in=goal_ids).values_list(
                "goal_id", "issue_id"
            )
        )
        ids = [issue_id for _, issue_id in links]
        seen = visible_work_items(access.user, access.workspace).filter(id__in=ids)
        self.items = {
            row["id"]: row
            for row in seen.values(
                "id",
                "name",
                "sequence_id",
                "project_id",
                "project__identifier",
                "state__name",
                "state__group",
                "created_by_id",
            )
        }
        # Listed in Plane (not archived, a draft or in triage) but not the viewer's to open.
        listed = set(
            Issue.issue_objects.filter(id__in=ids, project__deleted_at__isnull=True).values_list("id", flat=True)
        )
        self.by_goal, self.hidden = {}, {}
        for goal_id, issue_id in links:
            if issue_id in self.items:
                self.by_goal.setdefault(goal_id, []).append(self.items[issue_id])
            elif issue_id in listed:
                self.hidden[goal_id] = self.hidden.get(goal_id, 0) + 1
        self.assignees = {}
        for issue_id, user_id in IssueAssignee.objects.filter(
            issue_id__in=self.items, deleted_at__isnull=True
        ).values_list("issue_id", "assignee_id"):
            self.assignees.setdefault(issue_id, []).append(user_id)
        rolemap = access.rolemap
        self.people = {p["user_id"]: p for p in rolemap.active.values() if p.get("user_id")}

    def counted(self, goal_id):
        """A goal's work items that count: those that are not cancelled."""
        return [row for row in self.by_goal.get(goal_id, []) if row["state__group"] != "cancelled"]

    def progress(self, goal_id):
        rows = self.counted(goal_id)
        completed = sum(1 for row in rows if row["state__group"] == "completed")
        return {
            "total": len(rows),
            "completed": completed,
            "percent": round(100 * completed / len(rows)) if rows else None,
            "hidden": self.hidden.get(goal_id, 0),
        }

    def roles(self, goal_id):
        """A row for each role involved, the most work items first: the roles of the assignees and the creators
        of the goal's work items. A work item counts once for a role, however many of its people are on it."""
        rolemap, out = self.access.rolemap, {}
        for row in self.counted(goal_id):
            users = {user_id: "assignee" for user_id in self.assignees.get(row["id"], [])}
            if row["created_by_id"]:
                users[row["created_by_id"]] = "both" if row["created_by_id"] in users else "creator"
            for user_id, how in users.items():
                person = self.people.get(user_id)
                role = out.setdefault(
                    person["role_id"] if person else None,
                    {"people": set(), "items": set(), "completed": set(), "assignee": False, "creator": False},
                )
                role["people"].add(person["full_name"] if person else str(user_id))
                role["items"].add(row["id"])
                if row["state__group"] == "completed":
                    role["completed"].add(row["id"])
                role["assignee"] |= how in ("assignee", "both")
                role["creator"] |= how in ("creator", "both")
        rows = []
        for role_id, found in out.items():
            role = rolemap.roles.get(role_id) if role_id else None
            department = rolemap.departments.get(role["department_id"]) if role else None
            rows.append(
                {
                    "id": role_id,
                    "name": role["name"] if role else NOT_IN_CHART,
                    "department": department["name"] if department else None,
                    "people": len(found["people"]),
                    "names": sorted(found["people"]) if role else [],
                    "work_items": len(found["items"]),
                    "completed": len(found["completed"]),
                    "assignee": found["assignee"],
                    "creator": found["creator"],
                }
            )
        return sorted(rows, key=lambda r: (r["id"] is None, -r["work_items"], r["name"].lower()))


def goal_dict(goal, work=None, groups=None):
    out = {
        "id": goal.id,
        "name": goal.name,
        "description": goal.description,
        "target_date": goal.target_date,
        "status": goal.status,
        "status_label": STATUS_WORDS[goal.status],
        "status_note": goal.status_note,
        "status_by": person_name(goal.status_by) if goal.status_by_id else None,
        "status_at": goal.status_at,
    }

    if work is not None:
        out["progress"] = work.progress(goal.id)
        out["roles"] = work.roles(goal.id)
    if groups is not None:
        out["groups"] = groups.get(goal.id, [])
    return out


def our_goals(workspace):
    return KpiGoal.objects.filter(workspace=workspace, retired_at__isnull=True).select_related("status_by")


def listing(access, only_open=False):
    goals = our_goals(access.workspace)
    if only_open:
        goals = goals.filter(status=GoalStatus.OPEN)
    # Open goals first, the soonest target date first, then by name.
    goals = sorted(
        goals,
        key=lambda g: (g.status != GoalStatus.OPEN, g.target_date or datetime.date.max, g.name.lower()),
    )
    work = Work(access, [g.id for g in goals])
    groups = {}
    for goal_id, name in (
        KpiGroup.objects.filter(workspace=access.workspace, retired_at__isnull=True)
        .order_by("name")
        .values_list("goal_id", "name")
    ):
        groups.setdefault(goal_id, []).append(name)
    return [goal_dict(goal, work, groups) for goal in goals]


def marked(access, period=None):
    """How the goals went in a quarter (today's when none is named), for the Goals tab: {quarter, marks, states,
    kpis: {individual goal id: {not_met, met, exceeded, people, state}}, goals: {company goal id: {state, people}}}.
    people is everyone who has the goal on their form, each {id, name, mark} with mark None until they have one;
    under a company goal a person is there once, with the mark of their goals under it weighted together, and state
    is what those marks add up to (kpi_widgets.state_of). Only the people whose marks the viewer may read are there
    (kpis.Seat): everyone for an admin, a line manager's people and themself, or the viewer alone."""
    workspace, rolemap, seat = access.workspace, access.rolemap, seat_of(access)
    year, quarter = period or quarter_of(workspace_today(workspace))
    forms = Forms(workspace, None, (year, quarter))
    results = Results(workspace, rolemap, year, quarter)
    counts, under = {}, {}
    for person in sorted(rolemap.active.values(), key=lambda p: p["full_name"].lower()):
        if not seat.reads_person(person["id"]):
            continue
        who = {"id": str(person["id"]), "name": person["full_name"]}
        mine = {}
        for row in forms.of(person):
            points = results.points(person["id"], row)
            tally = counts.setdefault(str(row["kpi_id"]), {**dict.fromkeys(MARK_KEYS, 0), "people": []})
            if points is not None:
                tally[MARK_KEYS[points]] += 1
            tally["people"].append({**who, "mark": MARK_KEYS[points] if points is not None else None})
            mine.setdefault(str(row["goal"]["id"]), []).append((row["weight"], points))
        for goal_id, pairs in mine.items():
            under.setdefault(goal_id, []).append({**who, "mark": mark_of(total_of(pairs))})
    for tally in counts.values():
        tally["state"] = kpi_widgets.state_of([p["mark"] for p in tally["people"]])
    return {
        "quarter": quarter_label(year, quarter),
        "marks": MARKS,
        "states": kpi_widgets.STATES,
        "kpis": counts,
        "goals": {
            goal_id: {"state": kpi_widgets.state_of([p["mark"] for p in people]), "people": people}
            for goal_id, people in under.items()
        },
    }


def answer_of(access, period=None):
    return {
        "can_edit": seat_of(access).edits_library,
        "statuses": STATUS_WORDS,
        "departments": departments_of(access.rolemap),
        "goals": listing(access),
        "marked": marked(access, period),
    }


def detail(access, goal):
    work = Work(access, [goal.id])
    names = work.people
    rows = sorted(work.by_goal.get(goal.id, []), key=lambda r: (r["project__identifier"], r["sequence_id"]))
    groups = list(
        KpiGroup.objects.filter(workspace=access.workspace, goal=goal, retired_at__isnull=True)
        .order_by("name")
        .values_list("name", flat=True)
    )
    return {
        "can_edit": seat_of(access).edits_library,
        "statuses": STATUS_WORDS,
        "departments": departments_of(access.rolemap),
        "goal": goal_dict(goal, work, {goal.id: groups}),
        "work_items": [
            {
                "id": row["id"],
                "project_id": row["project_id"],
                "key": f"{row['project__identifier']}-{row['sequence_id']}",
                "name": row["name"],
                "state": row["state__name"],
                "group": row["state__group"],
                "assignees": sorted(
                    names[user_id]["full_name"] for user_id in work.assignees.get(row["id"], []) if user_id in names
                ),
            }
            for row in rows[:SHOWN]
        ],
        "more": max(0, len(rows) - SHOWN),
    }


# ---- the views --------------------------------------------------------------------------------------------
class Goals(WorkspaceEndpoint):
    """GET .../goals/: the company's goals, each with how far its work items are and the roles involved, counted
    for whoever is looking. A goal is added and changed at .../kpis/goals/ (kpis.py)."""

    def get(self, request, slug):
        # ?year=&quarter=: the quarter whose marks the Goals tab counts (today's when none is named).
        period = quarter_in(request.query_params, workspace_today(self.access.workspace))
        return Response(answer_of(self.access, period), status=status.HTTP_200_OK)


class GoalDetail(WorkspaceEndpoint):
    """GET .../goals/<id>/: one goal, its linked work items the person looking may open, and its department goals."""

    def get(self, request, slug, goal_id):
        goal = one_of_ours(KpiGoal, self.access.workspace, goal_id, "goal")
        return Response(detail(self.access, goal), status=status.HTTP_200_OK)


class GoalStatusView(WorkspaceEndpoint):
    """PUT .../goals/<id>/status/: say whether the goal was achieved. Body: status (open, achieved, missed), note."""

    @transaction.atomic
    def put(self, request, slug, goal_id):
        seat_of(self.access).require_library()
        body = body_of(request)
        goal = one_of_ours(KpiGoal, self.access.workspace, goal_id, "goal")
        new = body.get("status")
        if new not in GoalStatus.values:
            raise invalid("status", f"Status: choose one of {', '.join(GoalStatus.values)}.")
        was = goal.status
        goal.status = new
        goal.status_note = text_in(body, "note", "The note", 2000)
        goal.status_by, goal.status_at = self.access.user, timezone.now()
        goal.save(update_fields=["status", "status_note", "status_by", "status_at", "updated_at"])
        self.access.record(
            "settings",
            "goal_status_changed",
            "kpi_goal",
            goal.id,
            f'Marked the goal "{goal.name}" {STATUS_WORDS[new].lower()}',
            before={"status": was},
            after={"status": new, "note": goal.status_note},
        )
        return Response(detail(self.access, goal), status=status.HTTP_200_OK)


def link_of(access, project, issue):
    link = GoalWorkItem.objects.filter(issue=issue, goal__retired_at__isnull=True).select_related("goal").first()
    try:
        work_items.require_edit(access, project, issue)
        can_edit = True
    except TeamosError:
        can_edit = False
    goal = link.goal if link else None
    return {
        "goal": {"id": goal.id, "name": goal.name, "status": goal.status} if goal else None,
        "goals": [
            {"id": g.id, "name": g.name}
            for g in our_goals(access.workspace).filter(status=GoalStatus.OPEN).order_by("name")
        ],
        "can_edit": can_edit,
    }


class WorkItemGoal(WorkspaceEndpoint):
    """GET, PUT .../projects/<project_id>/work-items/<issue_id>/goal/: the goal a work item is linked to, and
    the open goals to choose from. Body of PUT: goal_id, or null to take it off its goal."""

    def get(self, request, slug, project_id, issue_id):
        project = work_items.project_of(self.access, project_id)
        work_items.require_read(self.access, project)
        issue = work_items.work_item_of(self.access, project, issue_id)
        work_items.require_read(self.access, project, issue)
        return Response(link_of(self.access, project, issue), status=status.HTTP_200_OK)

    @transaction.atomic
    def put(self, request, slug, project_id, issue_id):
        access = self.access
        project = work_items.project_of(access, project_id)
        issue = work_items.work_item_of(access, project, issue_id)
        work_items.require_edit(access, project, issue)
        one_at_a_time("goal-of", issue.id)  # a work item has one goal: two changes at once take turns
        body = body_of(request)
        goal_id = id_in(body, "goal_id")
        goal = None
        if goal_id is not None:
            goal = KpiGoal.one(access.workspace, goal_id)
            if goal is None:
                raise invalid("goal_id", "Goal: this goal is not in the workspace, or it was removed.")
        link = GoalWorkItem.objects.filter(issue=issue).select_related("goal").first()
        was = link.goal if link else None
        if goal is not None and goal.status != GoalStatus.OPEN and (was is None or was.id != goal.id):
            # As when a work item is created (work_items.check_create): a goal that is closed takes no more work.
            raise invalid("goal_id", f'Company goal: "{goal.name}" is no longer open. Choose an open goal.')
        key = work_items.name_of(issue, project)
        if (was.id if was else None) != (goal.id if goal else None):
            if goal is None:
                link.delete()
                said = f'Took {key} off the goal "{was.name}"'
            elif link is None:
                GoalWorkItem.objects.create(workspace=access.workspace, goal=goal, issue=issue, linked_by=access.user)
                said = f'Linked {key} to the goal "{goal.name}"'
            else:
                link.goal, link.linked_by = goal, access.user
                link.save(update_fields=["goal", "linked_by", "updated_at"])
                said = f'Moved {key} from the goal "{was.name}" to "{goal.name}"'
            access.record(
                "tickets",
                "goal_changed",
                "work_item",
                issue.id,
                said,
                before={"goal": was.name if was else None},
                after={"goal": goal.name if goal else None},
            )
        return Response(link_of(access, project, issue), status=status.HTTP_200_OK)


# ---- on a dashboard ---------------------------------------------------------------------------------------
def goals_data(access, config):
    rows = listing(access, only_open=config.get("show") != "all")
    return {
        "goals": rows,
        "statuses": STATUS_WORDS,
        "hidden_projects": 0,
        "note": None if rows else "There are no goals to show: add one on the Goals tab of the KPIs page.",
    }


register(
    Kind(
        key="goals",
        label="Goals",
        description="A row for each of the company's goals: how many of its linked work items are completed, "
        "whether it was achieved, and the roles involved.",
        width=12,
        height=2,
        data=goals_data,
        options=(Option("show", "Show", (("open", "Open goals"), ("all", "All goals")), "open"),),
        filters=False,
    )
)
