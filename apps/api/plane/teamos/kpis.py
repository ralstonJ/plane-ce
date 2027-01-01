# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Goals in three levels, marked each quarter (ADR 0032, which amends 0030 and 0031), beside the KPIs that are
dashboards of measures (ADR 0011).

A company goal is the company's (goals.py). A department goal (a group) is a named set of individual goals under
one company goal, for the departments named on it, or for every department when none is. An individual goal (a
KPI) is what the holders of one role are expected to do: it is a goal of that role alone, under a department goal
of the role's department or a common one, and is never shared between roles (ADR 0033). A role's form is its
individual goals, each with a weight in percent; the weights total 100. A goal nobody wants is archived: it leaves
the form, and can be restored.

Each quarter every individual goal on a person's form gets a mark: not met (0), met (1) or exceeded (2). A goal
marked by hand is marked by the person's line manager or an admin, with what the person did. A goal with a measure
(kpi_measures.py) is marked from the work items of a project, whenever it is read. The total is the marks
weighted, from 0 to 2, over the goals marked so far. A person may also have goals of their own (ADR 0035), each
with a weight that is part of their 100%: the role's goals then share what is left (fitted, ADR 0037).

Every quarter has its own individual goals (ADR 0040): a goal is a goal of one quarter, the forms and a person's
goals are read for a quarter, and the next quarter's are set before it begins, from nothing or as a copy of an
earlier quarter's. A quarter that has ended keeps its goals as they were: they are read, and marked, not changed.
Company goals and department goals are not of a quarter.

Who sees and changes what (ADR 0043, which amends 0030): the instance admin and the workspace's admins see
everyone's goals, forms and marks, add and change goals at every level, and mark everyone. A line manager, anyone
with people under them in the org chart today, reads and marks those people, and sees the roles directly under
them; they change no goal. Anyone else sees their own: the company and department goals, the goals of their own
role and those that are theirs alone, and their own marks.
"""

from django.db import connection, transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response

from .errors import TeamosError
from .field_values import person_name
from . import kpi_measures
from .models import GoalWorkItem, Kpi, KpiGoal, KpiGroup, KpiGroupDepartment, KpiScore, RoleKpi
from .permissions import workspace_today
from .plane import Project
from .structure import body_of, date_in, id_in, invalid, name_in
from .views import WorkspaceEndpoint
from .widgets import visible_projects, visible_work_items

NAME_LIMIT = 255
TEXT_LIMIT = 2000
MAX_FORM = 30
# The marks, by their points: 0, 1, 2.
MARK_KEYS = ("not_met", "met", "exceeded")
MARKS = {"exceeded": "Exceeded", "met": "Met", "not_met": "Not met"}
ADMINS_ONLY = "Only the instance admin or an admin of the workspace changes goals."


# ---- quarters, marks and totals -------------------------------------------------------------------------
def quarter_of(day):
    return day.year, (day.month - 1) // 3 + 1


def quarter_before(year, quarter):
    return (year - 1, 4) if quarter == 1 else (year, quarter - 1)


def quarter_after(year, quarter):
    return (year + 1, 1) if quarter == 4 else (year, quarter + 1)


def quarter_label(year, quarter):
    return f"Q{quarter} {year}"


def this_quarter(workspace):
    return quarter_of(workspace_today(workspace))


def in_quarter(rows, period, of=""):
    """The rows of one quarter; of: the path to the goal that has it ("kpi__")."""
    return rows.filter(**{f"{of}year": period[0], f"{of}quarter": period[1]})


def still_open(workspace, period):
    """Refuses a change to the goals of a quarter that has ended."""
    now = this_quarter(workspace)
    if tuple(period) < now:
        raise TeamosError(
            f"{quarter_label(*period)} has ended: its goals are kept as they were. Change the goals of "
            f"{quarter_label(*now)} or of a later quarter.",
            code="quarter_ended",
            status=409,
        )


def quarter_in(source, today):
    """The year and quarter a request names (both, or neither for the quarter today is in)."""
    year, quarter = source.get("year"), source.get("quarter")
    if year in (None, "") and quarter in (None, ""):
        return quarter_of(today)
    try:
        year, quarter = int(year), int(quarter)
    except (TypeError, ValueError):
        raise invalid("quarter", "Quarter: a year and a quarter from 1 to 4.") from None
    if not (2000 <= year <= 2100 and 1 <= quarter <= 4):
        raise invalid("quarter", "Quarter: a year and a quarter from 1 to 4.")
    return year, quarter


def mark_of(total):
    """The mark of a total from 0 to 2: exceeded from 1.5, met from 1, not met under it. None while there is none."""
    if total is None:
        return None
    return "exceeded" if total >= 1.5 else "met" if total >= 1 else "not_met"


def total_of(pairs):
    """The marks weighted, over the goals marked: pairs of (weight, points or None). None while none is marked."""
    marked = [(weight, points) for weight, points in pairs if points is not None]
    weights = sum(weight for weight, _ in marked)
    if not weights:
        return None
    return round(sum(weight * points for weight, points in marked) / weights, 2)


# ---- who may ------------------------------------------------------------------------------------------
def below(rolemap, person_id):
    """The ids of everyone under a person today, through their managers."""
    managers, out = rolemap.managers(), set()
    for other in managers:
        seen, current = set(), managers.get(other)
        while current and current not in seen:
            if current == person_id:
                out.add(other)
                break
            seen.add(current)
            current = managers.get(current)
    return out


class Seat:
    """What the person looking may do with goals and marks (ADR 0043). The instance admin and an admin of the
    workspace see everyone's, mark everyone and change the goals. A line manager, who has people under them in
    the org chart today, reads and marks those people and changes no goal. Anyone else reads their own."""

    def __init__(self, access):
        self.access, self.rolemap = access, access.rolemap
        self.me = access.person["id"] if access.person else None
        self.role = access.person["role_id"] if access.person else None
        self.all = access.sees_everyone
        self.edits_library = self.all
        self.under = below(self.rolemap, self.me) if self.me and not self.all else set()
        # The roles directly under a line manager: those that report to their role, and those of the people who
        # report to them. Their page shows these beside their own, not the roles further down.
        managers = self.rolemap.managers() if self.under else {}
        self.roles_direct = {role["id"] for role in self.rolemap.children(self.role)} if self.under else set()
        self.roles_direct |= {self.rolemap.active[pid]["role_id"] for pid in self.under if managers.get(pid) == self.me}

    def marks_person(self, person_id):
        """Whether they give this person's marks: an admin anyone's, a line manager those of the people under
        them."""
        return self.all or person_id in self.under

    def manages_person(self, person_id):
        """Whether they change this person's own goals: those who change goals."""
        return self.all

    def reads_person(self, person_id):
        return self.marks_person(person_id) or person_id == self.me

    def manages_role(self, role_id):
        return self.all

    def shows_role(self, role_id):
        """Whether the page lists a role: every one for those who see everyone's; for anyone else their own, and
        for a line manager the roles directly under them too."""
        return self.all or role_id == self.role or role_id in self.roles_direct

    def shows_goal(self, kpi):
        """Whether the page lists an individual goal: a goal of a role with that role, one that is a person's alone
        for that person and for a line manager who is shown their role, and one that is neither's for everybody."""
        if self.all:
            return True
        if kpi.person_id:
            if kpi.person_id == self.me:
                return True
            theirs = self.rolemap.active.get(kpi.person_id)
            return kpi.person_id in self.under and theirs is not None and self.shows_role(theirs["role_id"])
        return kpi.role_id is None or self.shows_role(kpi.role_id)

    def require_library(self):
        if not self.edits_library:
            raise TeamosError(ADMINS_ONLY, code="not_allowed", status=403)


# ---- reading ------------------------------------------------------------------------------------------
def forms_of(workspace, role_ids=None, period=None):
    """{role id: [its form's rows of a quarter (today's when none is named), in order]}; an archived goal is off
    every form."""
    rows = RoleKpi.objects.filter(workspace=workspace, kpi__retired_at__isnull=True).select_related(
        "kpi", "kpi__group", "kpi__group__goal", "kpi__project"
    )
    rows = in_quarter(rows, period or this_quarter(workspace), "kpi__")
    if role_ids is not None:
        rows = rows.filter(role_id__in=role_ids)
    out = {}
    for row in rows.order_by("position", "created_at"):
        out.setdefault(row.role_id, []).append(row_of(row.kpi, row.weight))
    return out


def row_of(kpi, weight, personal=False):
    group = kpi.group
    return {
        "kpi_id": kpi.id,
        "name": kpi.name,
        "description": kpi.description,
        "target": kpi.target,
        "group": {"id": group.id, "name": group.name},
        "goal": {"id": group.goal_id, "name": group.goal.name},
        "weight": weight,
        # As it was set: on the role's form, or on the person's own goal. weight is what it counts for.
        "form_weight": weight,
        "measured": bool(kpi.measure),
        "how": kpi_measures.words(kpi),
        # A goal of this person only, not of their role.
        "personal": personal,
        "kpi": kpi,
    }


def personal_of(workspace, person_ids=None, period=None):
    """{person id: [the rows of the goals that are theirs alone in a quarter, by name]} (ADR 0035)."""
    kpis = Kpi.objects.filter(workspace=workspace, person__isnull=False, retired_at__isnull=True)
    kpis = in_quarter(kpis, period or this_quarter(workspace))
    if person_ids is not None:
        kpis = kpis.filter(person_id__in=person_ids)
    out = {}
    for kpi in kpis.select_related("group", "group__goal", "project").order_by("name"):
        out.setdefault(kpi.person_id, []).append(row_of(kpi, kpi.weight or 1, True))
    return out


def spread(total, weights):
    """total, in whole percents, shared out in the proportions of weights; the largest remainders get the odd ones."""
    whole = sum(weights)
    if not whole:
        return list(weights)
    exact = [weight * total / whole for weight in weights]
    out = [int(part) for part in exact]
    most = sorted(range(len(exact)), key=lambda at: exact[at] - out[at], reverse=True)
    for at in most[: total - sum(out)]:
        out[at] += 1
    return out


def fitted(role_rows, own_rows):
    """A person's goals with weights that total 100 (ADR 0037). A goal of their own counts for the weight it was
    given, and the role's goals share what is left in the proportions of the role's form. With no goal of the
    role's, or own goals that take it all, every goal keeps its proportion of 100."""
    if not own_rows:
        return role_rows
    own = sum(row["weight"] for row in own_rows)
    if role_rows and own < 100:
        left = spread(100 - own, [row["weight"] for row in role_rows])
        return [{**row, "weight": weight} for row, weight in zip(role_rows, left)] + own_rows
    rows = role_rows + own_rows
    return [{**row, "weight": weight} for row, weight in zip(rows, spread(100, [row["weight"] for row in rows]))]


class Forms:
    """The goals of each person in a quarter (today's when none is named): those of their role's form, then those
    that are theirs alone, with the weights each counts for in that person's total, which total 100 (fitted)."""

    def __init__(self, workspace, people=None, period=None):
        roles = None if people is None else {p["role_id"] for p in people}
        self.roles = forms_of(workspace, roles, period)
        self.personal = personal_of(workspace, None if people is None else [p["id"] for p in people], period)

    def of(self, person):
        return fitted(self.roles.get(person["role_id"], []), self.personal.get(person["id"], []))


def shared_with(workspace, departments):
    """{department goal id: the ids of the departments it is for, by name}; one that is not in it is common."""
    out = {}
    for group_id, department_id in KpiGroupDepartment.objects.filter(workspace=workspace).values_list(
        "group_id", "department_id"
    ):
        if department_id in departments:
            out.setdefault(group_id, []).append(department_id)
    for ids in out.values():
        ids.sort(key=lambda d: departments[d]["name"].lower())
    return out


def applies(shared, group_id, department_id):
    """A department goal's individual goals are for a role of this department: it is common, or names it."""
    return group_id not in shared or department_id in shared[group_id]


def public(row):
    """A form's row without what only the server reads."""
    return {key: value for key, value in row.items() if key != "kpi"}


def scores_of(workspace, year, quarter, person_ids=None):
    """{person id: {kpi id: the row}} of the marks given by hand in one quarter."""
    rows = KpiScore.objects.filter(workspace=workspace, year=year, quarter=quarter).select_related("scored_by")
    if person_ids is not None:
        rows = rows.filter(person_id__in=person_ids)
    out = {}
    for row in rows:
        out.setdefault(row.person_id, {})[row.kpi_id] = row
    return out


class Results:
    """The marks of a quarter: those given by hand, and those counted from work items when they are asked for."""

    def __init__(self, workspace, rolemap, year, quarter, person_ids=None):
        self.workspace, self.rolemap, self.year, self.quarter = workspace, rolemap, year, quarter
        self.by_hand = scores_of(workspace, year, quarter, person_ids)
        self.countings, self.work_items = {}, {}

    def counting(self, kpi):
        if kpi.id not in self.countings:
            self.countings[kpi.id] = kpi_measures.counting(
                self.workspace, self.rolemap, kpi, self.year, self.quarter, self.work_items
            )
        return self.countings[kpi.id]

    def of(self, person_id, row):
        """{mark (points or None), figure, note, scored_by, scored_at} of one row of a person's form."""
        kpi = row["kpi"]
        if kpi.measure:
            counting = self.counting(kpi)
            if counting is None:
                return {"mark": None, "figure": row["how"], "note": "", "scored_by": None, "scored_at": None}
            found = counting.result(person_id)
            return {"mark": found["mark"], "figure": found["figure"], "note": "", "scored_by": None, "scored_at": None}
        score = self.by_hand.get(person_id, {}).get(kpi.id)
        return {
            "mark": score.mark if score else None,
            "figure": "",
            "note": score.note if score else "",
            "scored_by": person_name(score.scored_by) if score and score.scored_by else None,
            "scored_at": score.updated_at if score else None,
        }

    def points(self, person_id, row):
        return self.of(person_id, row)["mark"]

    def total(self, person_id, form):
        return total_of((row["weight"], self.points(person_id, row)) for row in form)


def quarters_of(workspace, period):
    """The quarters the page offers, the latest first: the next one, today's, the seven before it, the one shown,
    and every other that has a goal; each with how many goals it has."""
    now = this_quarter(workspace)
    counts = {}
    for year, quarter in Kpi.objects.filter(workspace=workspace, retired_at__isnull=True).values_list(
        "year", "quarter"
    ):
        counts[(year, quarter)] = counts.get((year, quarter), 0) + 1
    offered = {quarter_after(*now), tuple(period), *counts}
    at = now
    for _ in range(8):
        offered.add(at)
        at = quarter_before(*at)
    return [
        {
            "year": year,
            "quarter": quarter,
            "label": quarter_label(year, quarter),
            "goals": counts.get((year, quarter), 0),
            "when": "past" if (year, quarter) < now else "now" if (year, quarter) == now else "ahead",
        }
        for year, quarter in sorted(offered, reverse=True)
    ]


def library(access, period=None):
    """Everything the KPIs page shows of one quarter (today's when none is named), for whoever is looking."""
    workspace, rolemap, seat = access.workspace, access.rolemap, seat_of(access)
    now = this_quarter(workspace)
    period = tuple(period or now)
    ended = period < now
    goals = KpiGoal.objects.filter(workspace=workspace, retired_at__isnull=True).order_by("name")
    groups = KpiGroup.objects.filter(workspace=workspace, retired_at__isnull=True).order_by("name")
    kpis = in_quarter(Kpi.objects.filter(workspace=workspace, retired_at__isnull=True), period).order_by("name")
    kpis = kpis.select_related("project", "group")
    forms = forms_of(workspace, None, period)
    shared = shared_with(workspace, rolemap.departments)
    used = {}
    for rows in forms.values():
        for row in rows:
            used[row["kpi_id"]] = used.get(row["kpi_id"], 0) + 1
    archived = {}
    for kpi in (
        in_quarter(Kpi.objects.filter(workspace=workspace, retired_at__isnull=False), period)
        .select_related("group")
        .order_by("name")
    ):
        # A person's own goal is listed with the role they hold today.
        owner = rolemap.active.get(kpi.person_id)
        role_id = owner["role_id"] if owner else kpi.role_id
        if role_id is None:
            continue
        archived.setdefault(role_id, []).append(
            {
                "id": kpi.id,
                "name": kpi.name,
                "goal_id": kpi.group.goal_id,
                "person": owner["full_name"] if owner else None,
            }
        )
    roles = []
    for role in sorted(rolemap.roles.values(), key=lambda r: r["name"].lower()):
        if not seat.shows_role(role["id"]):
            continue
        department = rolemap.departments.get(role["department_id"])
        form = forms.get(role["id"], [])
        roles.append(
            {
                "id": role["id"],
                "name": role["name"],
                "department": department["name"] if department else None,
                "department_id": role["department_id"],
                "holders": [p["full_name"] for p in rolemap.holders(role["id"])],
                "can_edit": seat.manages_role(role["id"]) and not ended,
                "form": [public(row) for row in form],
                # Its goals that were archived, which may be restored.
                "archived": archived.get(role["id"], []),
                "total_weight": sum(row["weight"] for row in form),
            }
        )
    people = [
        {
            "id": p["id"],
            "full_name": p["full_name"],
            "role_id": p["role_id"],
            "role_name": rolemap.roles[p["role_id"]]["name"],
            "can_score": seat.marks_person(p["id"]),
            "is_me": p["id"] == seat.me,
        }
        for p in sorted(rolemap.active.values(), key=lambda p: (p["full_name"] or "").lower())
        if seat.reads_person(p["id"]) and (p["id"] == seat.me or seat.shows_role(p["role_id"]))
    ]

    year, quarter = period
    quarters = quarters_of(workspace, period)
    shown = next(q for q in quarters if (q["year"], q["quarter"]) == period)
    # The latest earlier quarter with goals: what "Copy the goals of …" brings into a quarter that has none.
    earlier = next((q for q in quarters if (q["year"], q["quarter"]) < period and q["goals"]), None)
    return {
        # Goals of roles and people are changed while their quarter has not ended; company goals, always.
        "can_edit": seat.edits_library and not ended,
        "can_edit_goals": seat.edits_library,
        # Whether everyone's goals, forms and marks are here; otherwise the viewer's own, and no forms to set.
        "sees_everyone": seat.all,
        "me": seat.me,
        "goals": [
            {
                "id": g.id,
                "name": g.name,
                "description": g.description,
                "target_date": g.target_date,
                "status": g.status,
            }
            for g in goals
        ],
        "departments": departments_of(rolemap),
        "groups": [
            # The departments it is for; none: every department's.
            {"id": g.id, "name": g.name, "goal_id": g.goal_id, "department_ids": shared.get(g.id, [])}
            for g in groups
        ],
        "kpis": [
            {
                "id": k.id,
                "name": k.name,
                "description": k.description,
                "target": k.target,
                "group_id": k.group_id,
                # The company goal it is under.
                "goal_id": k.group.goal_id,
                # The role it is a goal of; a goal of its role with no weight yet is not on the form.
                "role_id": k.role_id,
                # Whose alone it is (their role today, to list it with), and its weight; null: a goal of a role.
                "person": person_of(rolemap, k.person_id),
                "weight": k.weight,
                # The departments of its department goal; none: every department's.
                "department_ids": shared.get(k.group_id, []),
                # How it is marked: by hand (measure null), or from the work items of a project.
                "measure": k.measure,
                "project": {"id": k.project_id, "name": k.project.name} if k.project_id and k.measure else None,
                "how": kpi_measures.words(k),
                "roles": used.get(k.id, 0),
            }
            for k in kpis
            if seat.shows_goal(k)
        ],
        "roles": roles,
        "people": people,
        # The quarter shown: its goals, forms and archived goals. when: past, now or ahead.
        "quarter": {**shown, "copy_from": earlier if not ended and seat.edits_library else None},
        "today": {"year": now[0], "quarter": now[1], "label": quarter_label(*now)},
        "quarters": quarters,
        "marks": MARKS,
    }


def person_of(rolemap, person_id):
    person = rolemap.active.get(person_id) if person_id else None
    return {"id": person["id"], "full_name": person["full_name"], "role_id": person["role_id"]} if person else None


def scorecard(access, person_id, year, quarter, seat=None):
    """A person's form with their scores of one quarter, their total and its mark."""
    seat = seat or seat_of(access)
    person = access.rolemap.active.get(person_id)
    if person is None:
        raise TeamosError("This person is not in the org chart today.", code="not_found", status=404)
    if not seat.reads_person(person_id):
        raise TeamosError(
            "A person's marks are read by them, by those above them in the org chart, by the instance admin and by "
            "admins of the workspace.",
            code="not_allowed",
            status=403,
        )
    role = access.rolemap.roles[person["role_id"]]
    form = Forms(access.workspace, [person], (year, quarter)).of(person)
    results = Results(access.workspace, access.rolemap, year, quarter, [person_id])
    rows = []
    for row in form:
        found = results.of(person_id, row)
        points = found["mark"]
        rows.append(
            {
                **public(row),
                **found,
                # not_met, met or exceeded; None while it has no mark.
                "mark": MARK_KEYS[points] if points is not None else None,
                "points": points,
                "weighted": round(row["weight"] * points / 100, 2) if points is not None else None,
            }
        )
    total = total_of((row["weight"], row["points"]) for row in rows)
    return {
        "person": {"id": person["id"], "full_name": person["full_name"]},
        "role": {"id": role["id"], "name": role["name"]},
        "year": year,
        "quarter": quarter,
        "label": quarter_label(year, quarter),
        "rows": rows,
        "total": total,
        "mark": mark_of(total),
        "scored": sum(1 for row in rows if row["points"] is not None),
        "of": len(rows),
        "can_score": seat.marks_person(person_id),
        "marks": MARKS,
    }


# ---- reading the request ---------------------------------------------------------------------------------
def text_in(body, field, what, limit):
    value = body.get(field)
    if value in (None, ""):
        return ""
    if not isinstance(value, str):
        raise invalid(field, f"{what} must be text.")
    value = value.strip()
    if len(value) > limit:
        raise invalid(field, f"{what} is at most {limit} characters long.")
    return value


def departments_in(rolemap, body):
    """The departments a department goal is for: a list of their ids; none makes it common to every department."""
    ids = body.get("department_ids")
    if ids in (None, ""):
        return []
    if not isinstance(ids, list):
        raise invalid("department_ids", "Departments: a list of the departments this department goal is for.")
    out = []
    for value in ids:
        department_id = id_in({"id": value}, "id")
        if department_id not in rolemap.departments:
            raise invalid("department_ids", "Departments: one of them is not in the org structure, or was retired.")
        if department_id not in out:
            out.append(department_id)
    return out


def share(group, department_ids):
    KpiGroupDepartment.objects.filter(group=group).exclude(department_id__in=department_ids).delete()
    have = set(KpiGroupDepartment.objects.filter(group=group).values_list("department_id", flat=True))
    KpiGroupDepartment.objects.bulk_create(
        KpiGroupDepartment(workspace=group.workspace, group=group, department_id=d)
        for d in department_ids
        if d not in have
    )


def shared_words(rolemap, department_ids):
    names = sorted(rolemap.departments[d]["name"] for d in department_ids)
    return ", ".join(names) if names else "every department"


def measure_projects(access):
    """The projects a goal can be marked from, by name: every one for an admin of the workspace, and for anyone
    else those they are a member of, so a measure tells nobody about a project they could not open."""
    if access.is_admin:
        projects = Project.objects.filter(workspace=access.workspace)
    else:
        projects = visible_projects(access.user, access.workspace)
    return projects.filter(archived_at__isnull=True, deleted_at__isnull=True).order_by("name")


def measure_in(access, body, kpi=None):
    """(project, measure) a request gives an individual goal: both None for one marked by hand; what it has when
    the request names neither."""
    if "measure" not in body and kpi is not None:
        return kpi.project, kpi.measure
    raw = body.get("measure")
    if raw in (None, ""):
        return None, None
    project_id = id_in(body, "project_id")
    if kpi is not None and kpi.project_id == project_id and kpi.project is not None:
        project = kpi.project  # the project it is marked from already stays, whoever changes the goal
    else:
        project = measure_projects(access).filter(id=project_id).first()
    if project is None:
        raise invalid("project_id", "Project: choose a project you are a member of, whose work items mark this goal.")
    return project, kpi_measures.clean(project, raw)


def one_at_a_time(what, row_id):
    """Until this request's transaction ends, no other request holds the same lock: a check and the write it
    allows are not interleaved with another's. Outside a transaction it holds nothing."""
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", [f"teamos-{what}:{row_id}"])


def departments_of(rolemap):
    """The departments of the org chart, by name."""
    rows = sorted(rolemap.departments.values(), key=lambda d: d["name"].lower())
    return [{"id": d["id"], "name": d["name"]} for d in rows]


def seat_of(access):
    """The person's seat, worked out once a request."""
    if not hasattr(access, "kpi_seat"):
        access.kpi_seat = Seat(access)
    return access.kpi_seat


def free_name(model, workspace, name, what, current=None):
    taken = model.objects.filter(workspace=workspace, retired_at__isnull=True, name__iexact=name)
    if current is not None:
        taken = taken.exclude(id=current.id)
    if taken.exists():
        raise invalid("name", f'There is a {what} called "{name}" already.', status_code=409)
    return name


def one_of_ours(model, workspace, row_id, what):
    row = model.objects.filter(workspace=workspace, id=row_id, retired_at__isnull=True).first() if row_id else None
    if row is None:
        raise TeamosError(f"This {what} is not in the workspace, or it was removed.", code="not_found", status=404)
    return row


def goal_in(workspace, body, current=None):
    if "goal_id" not in body and current is not None:
        return current
    goal_id = id_in(body, "goal_id")
    if goal_id is None:
        raise invalid("goal_id", "Company goal: choose the company goal this department goal is under.")
    goal = KpiGoal.one(workspace, goal_id)
    if goal is None:
        raise invalid("goal_id", "Company goal: this company goal is not in the workspace, or it was removed.")
    return goal


def group_in(workspace, body, current=None):
    if "group_id" not in body and current is not None:
        return current
    group_id = id_in(body, "group_id")
    if group_id is None:
        raise invalid("group_id", "Department goal: choose the department goal this goal is under.")
    group = KpiGroup.objects.filter(workspace=workspace, id=group_id, retired_at__isnull=True).first()
    if group is None:
        raise invalid("group_id", "Department goal: this department goal is not in the workspace, or it was removed.")
    return group


def taken_by(workspace, role, name, period, current=None):
    """A role has one goal of a name in a quarter; two roles may each have a goal of the same name."""
    taken = Kpi.objects.filter(workspace=workspace, retired_at__isnull=True, role_id=role["id"], name__iexact=name)
    taken = in_quarter(taken, period)
    if current is not None:
        taken = taken.exclude(id=current.id)
    if taken.exists():
        raise invalid(
            "name", f'"{role["name"]}" has a goal called "{name}" in {quarter_label(*period)} already.', status_code=409
        )


def role_in(access, body, group=None):
    """The role a request makes an individual goal a goal of: one the person may change the form of, in a
    department the department goal, when one is named, is for."""
    role = access.rolemap.roles.get(id_in(body, "role_id"))
    if role is None:
        raise invalid("role_id", "Role: choose the role this goal is for.")
    own(access, role["id"], role["name"])
    if group is not None:
        fits(access, group, role)
    return role


def group_for(access, goal, role):
    """The department goal that puts a role's goal under a company goal: the first one of that company goal that
    is for the role's department (or common). With none, one is made for that department, named after it; nobody
    names it, as the page shows the department (ADR 0034)."""
    workspace, rolemap = access.workspace, access.rolemap
    shared = shared_with(workspace, rolemap.departments)
    groups = KpiGroup.objects.filter(workspace=workspace, goal=goal, retired_at__isnull=True)
    for group in groups.order_by("created_at", "id"):
        if applies(shared, group.id, role["department_id"]):
            return group
    department = rolemap.departments.get(role["department_id"])
    base = f"{department['name'] if department else 'Every department'} · {goal.name}"[: NAME_LIMIT - 5]
    name, n = base, 1
    while KpiGroup.objects.filter(workspace=workspace, retired_at__isnull=True, name__iexact=name).exists():
        n += 1
        name = f"{base} {n}"
    group = KpiGroup.objects.create(workspace=workspace, goal=goal, name=name)
    if department:
        share(group, [department["id"]])
    return group


def person_in(access, body):
    """The person a request makes a goal a goal of alone: one the reader marks."""
    person = access.rolemap.active.get(id_in(body, "person_id"))
    if person is None:
        raise invalid("person_id", "Person: this person is not in the org chart today.")
    marks_them(access, person)
    return person


def marks_them(access, person):
    if not seat_of(access).manages_person(person["id"]):
        raise TeamosError(
            f"You may not change the goals of {person['full_name']}: only the instance admin or an admin of the "
            "workspace changes a person's goals.",
            code="not_allowed",
            status=403,
        )


def is_weight(weight):
    return isinstance(weight, int) and not isinstance(weight, bool) and 1 <= weight <= 100


def weight_in(body, current=None):
    if "weight" not in body and current is not None:
        return current
    weight = body.get("weight")
    if not is_weight(weight):
        raise invalid("weight", "Weight: a whole number from 1 to 100.")
    return weight


def taken_for(workspace, person, name, period, current=None):
    """A person has one goal of a name in a quarter, among those that are theirs alone."""
    taken = Kpi.objects.filter(workspace=workspace, retired_at__isnull=True, person_id=person["id"], name__iexact=name)
    taken = in_quarter(taken, period)
    if current is not None:
        taken = taken.exclude(id=current.id)
    if taken.exists():
        raise invalid(
            "name",
            f'{person["full_name"]} has a goal called "{name}" in {quarter_label(*period)} already.',
            status_code=409,
        )


def room_for(workspace, person, weight, period, current=None):
    """A person's own goals of a quarter are part of their 100%: together they take at most all of it."""
    others = Kpi.objects.filter(workspace=workspace, retired_at__isnull=True, person_id=person["id"])
    others = in_quarter(others, period)
    if current is not None:
        others = others.exclude(id=current.id)
    taken = sum(w or 0 for w in others.values_list("weight", flat=True))
    if taken + weight > 100:
        has = (
            f"{person['full_name']}'s other own goals already take {taken}%" if taken else "A person's goals total 100%"
        )
        raise invalid("weight", f"Weight: {has}, so this one can be at most {100 - taken}%.", code="weights")


def placed(access, body, role=None, current=None):
    """(group, role) of an individual goal a request adds or changes: under the company goal it names (goal_id),
    or under a department goal (group_id). A new goal names its role; one being changed keeps the role it has."""
    workspace = access.workspace
    if body.get("goal_id"):
        goal = goal_in(workspace, body)
        role = role or role_in(access, body)
        if current is not None and current.goal_id == goal.id:
            return current, role
        return group_for(access, goal, role), role
    group = group_in(workspace, body, current)
    if role is None and (current is None or body.get("role_id")):
        role = role_in(access, body, group)
    elif role is not None and "group_id" in body:
        fits(access, group, role)
    return group, role


def own(access, role_id, name):
    if not seat_of(access).manages_role(role_id):
        raise TeamosError(
            f'You may not change the goals of "{name}": only the instance admin or an admin of the workspace '
            "changes a role's goals.",
            code="not_allowed",
            status=403,
        )


def fits(access, group, role):
    """A role's goal is under a department goal of its department, or a common one."""
    rolemap = access.rolemap
    shared = shared_with(access.workspace, rolemap.departments)
    if applies(shared, group.id, role["department_id"]):
        return
    department = rolemap.departments.get(role["department_id"])
    raise invalid(
        "group_id",
        f'The department goal "{group.name}" is for {shared_words(rolemap, shared[group.id])}, and '
        f'"{role["name"]}" is in {department["name"] if department else "no department"}. Choose another department '
        "goal, or add that department to it on the Goals tab first.",
        code="other_department",
    )


def goal_of(access, kpi_id, archived=False):
    """An individual goal the person may change: any, for those who change goals (Seat)."""
    workspace = access.workspace
    kpi = Kpi.objects.filter(workspace=workspace, id=kpi_id, retired_at__isnull=not archived).first()
    if kpi is None:
        said = "is not archived" if archived else "is not in the workspace, or it was archived"
        raise TeamosError(f"This goal {said}.", code="not_found", status=404)
    role = access.rolemap.roles.get(kpi.role_id)
    if role is not None:
        own(access, role["id"], role["name"])
    elif kpi.person_id is None and not seat_of(access).all:
        # No role holds it (the role was removed, or it never had one) and it is nobody's own.
        raise TeamosError("Only an admin changes a goal that belongs to no role.", code="not_allowed", status=403)
    allowed(access, kpi)
    return kpi, role


def allowed(access, kpi):
    """A person's own goal is changed by whoever marks them; one whose person has left, by an admin."""
    if kpi.person_id is None:
        return
    person = access.rolemap.active.get(kpi.person_id)
    if person is not None:
        marks_them(access, person)
    elif not seat_of(access).all:
        raise TeamosError("Only an admin changes the goal of a person who is not in the org chart.", status=403)


# ---- the views --------------------------------------------------------------------------------------------
class KpiEndpoint(WorkspaceEndpoint):
    def period(self):
        """The quarter the request is about (?year=&quarter=; today's when it names none): the one its answer
        shows, and the one a goal it adds is a goal of."""
        return quarter_in(self.request.query_params, workspace_today(self.access.workspace))

    def answer(self, status_code=status.HTTP_200_OK, **more):
        return Response({**library(self.access, self.period()), **more}, status=status_code)

    def editing(self):
        """Who changes goals, one change of a workspace's goals at a time: a name that must be free, a form or a
        person's goals that total 100 are checked against rows no other change is writing."""
        seat_of(self.access).require_library()
        one_at_a_time("goals", self.access.workspace.id)
        return self.access.workspace, body_of(self.request)

    def record(self, action, entity_type, entity_id, summary):
        self.access.record("settings", action, entity_type, entity_id, summary)


class KpiLibrary(KpiEndpoint):
    """GET .../kpis/: the goals, groups, KPIs and every role's form, and what the person looking may change."""

    def get(self, request, slug):
        return self.answer()


class KpiGoals(KpiEndpoint):
    """POST .../kpis/goals/: add a company goal. Body: name, description, target_date."""

    @transaction.atomic
    def post(self, request, slug):
        workspace, body = self.editing()
        name = free_name(KpiGoal, workspace, name_in(body, "name", NAME_LIMIT, "company goal"), "company goal")
        goal = KpiGoal.objects.create(
            workspace=workspace,
            name=name,
            description=text_in(body, "description", "The description", TEXT_LIMIT),
            target_date=date_in(body, "target_date", "Target date: a date as 2026-12-31, or nothing."),
        )
        self.record("kpi_goal_added", "kpi_goal", goal.id, f'Added the company goal "{name}"')
        return self.answer(status.HTTP_201_CREATED)


class KpiGoalDetail(KpiEndpoint):
    """PATCH .../kpis/goals/<id>/: its name, description and target date. DELETE: remove a company goal that has no
    department goal."""

    @transaction.atomic
    def patch(self, request, slug, goal_id):
        workspace, body = self.editing()
        goal = one_of_ours(KpiGoal, workspace, goal_id, "company goal")
        was = goal.name
        if "name" in body:
            goal.name = free_name(
                KpiGoal, workspace, name_in(body, "name", NAME_LIMIT, "company goal"), "company goal", goal
            )
        if "description" in body:
            goal.description = text_in(body, "description", "The description", TEXT_LIMIT)
        if "target_date" in body:
            goal.target_date = date_in(body, "target_date", "Target date: a date as 2026-12-31, or nothing.")
        goal.save(update_fields=["name", "description", "target_date", "updated_at"])
        said = f'Renamed the goal "{was}" to "{goal.name}"' if was != goal.name else f'Changed the goal "{goal.name}"'
        self.record("kpi_goal_changed", "kpi_goal", goal.id, said)
        return self.answer()

    @transaction.atomic
    def delete(self, request, slug, goal_id):
        workspace, _ = self.editing()
        goal = one_of_ours(KpiGoal, workspace, goal_id, "company goal")
        under = Kpi.objects.filter(group__goal=goal, group__retired_at__isnull=True)
        names = list(under.filter(retired_at__isnull=True).order_by("name").values_list("name", flat=True))
        if names:
            raise TeamosError(
                f'The company goal "{goal.name}" still has {len(names)} goal(s) for roles: {", ".join(names[:5])}. '
                "Move them to another company goal, or archive or delete them first.",
                code="in_use",
                status=409,
            )
        archived = under.count()
        if archived:
            raise TeamosError(
                f'The company goal "{goal.name}" still has {archived} archived goal(s) for roles. Delete them '
                "first, or restore them and move them to another company goal.",
                code="in_use",
                status=409,
            )
        linked = GoalWorkItem.objects.filter(goal=goal).count()
        if linked:
            raise TeamosError(
                f'The company goal "{goal.name}" still has {linked} work item(s) linked to it. Take them off it first.',
                code="in_use",
                status=409,
            )
        goal.retired_at = timezone.now()
        goal.save(update_fields=["retired_at", "updated_at"])
        # Its department goals hold nothing now, and go with it.
        goal.groups.filter(retired_at__isnull=True).update(retired_at=goal.retired_at)
        self.record("kpi_goal_removed", "kpi_goal", goal.id, f'Removed the company goal "{goal.name}"')
        return self.answer()


class KpiGroups(KpiEndpoint):
    """POST .../kpis/groups/: add a department goal. Body: name, goal_id, department_ids (the departments it is
    for; none: common to every department)."""

    @transaction.atomic
    def post(self, request, slug):
        workspace, body = self.editing()
        name = free_name(KpiGroup, workspace, name_in(body, "name", NAME_LIMIT, "department goal"), "department goal")
        goal = goal_in(workspace, body)
        group = KpiGroup.objects.create(workspace=workspace, name=name, goal=goal)
        departments = departments_in(self.access.rolemap, body)
        share(group, departments)
        self.record(
            "kpi_group_added",
            "kpi_group",
            group.id,
            f'Added the department goal "{name}" under "{goal.name}", for '
            f"{shared_words(self.access.rolemap, departments)}",
        )
        return self.answer(status.HTTP_201_CREATED)


class KpiGroupDetail(KpiEndpoint):
    """PATCH .../kpis/groups/<id>/: rename it, put it under another company goal or change its
    departments. DELETE: remove one that holds no goal."""

    @transaction.atomic
    def patch(self, request, slug, group_id):
        workspace, body = self.editing()
        group = one_of_ours(KpiGroup, workspace, group_id, "department goal")
        if "name" in body:
            group.name = free_name(
                KpiGroup, workspace, name_in(body, "name", NAME_LIMIT, "department goal"), "department goal", group
            )
        group.goal = goal_in(workspace, body, group.goal)
        group.save(update_fields=["name", "goal", "updated_at"])
        said = f'Changed the department goal "{group.name}"'
        if "department_ids" in body:
            departments = departments_in(self.access.rolemap, body)
            share(group, departments)
            said += f"; it is for {shared_words(self.access.rolemap, departments)}"
        self.record("kpi_group_changed", "kpi_group", group.id, said)
        return self.answer()

    @transaction.atomic
    def delete(self, request, slug, group_id):
        workspace, _ = self.editing()
        group = one_of_ours(KpiGroup, workspace, group_id, "department goal")
        # Archived goals count too: one restored later must still have its department goal.
        kpis = list(group.kpis.order_by("name").values_list("name", flat=True))
        if kpis:
            raise TeamosError(
                f'The department goal "{group.name}" still has {len(kpis)} goal(s) for roles: {", ".join(kpis[:5])}. '
                "Move them to another department goal or delete them first (archived ones too).",
                code="in_use",
                status=409,
            )
        group.retired_at = timezone.now()
        group.save(update_fields=["retired_at", "updated_at"])
        self.record("kpi_group_removed", "kpi_group", group.id, f'Removed the department goal "{group.name}"')
        return self.answer()


class KpiItems(KpiEndpoint):
    """POST .../kpis/items/: add an individual goal to a role, under a company goal. Body: name, role_id, goal_id
    (or group_id, a department goal of that company goal), description, target,
    and project_id with measure for one marked from work items. It is a goal of that role alone; it is on the
    role's form once the form is saved with a weight for it."""

    @transaction.atomic
    def post(self, request, slug):
        workspace, body = self.editing()
        name = name_in(body, "name", NAME_LIMIT, "goal")
        period = self.period()
        still_open(workspace, period)
        if body.get("person_id"):
            return self.personal(workspace, body, name, period)
        group, role = placed(self.access, body)
        taken_by(workspace, role, name, period)
        project, measure = measure_in(self.access, body)
        kpi = Kpi.objects.create(
            project=project,
            measure=measure,
            year=period[0],
            quarter=period[1],
            workspace=workspace,
            name=name,
            group=group,
            role_id=role["id"],
            description=text_in(body, "description", "The description", TEXT_LIMIT),
            target=text_in(body, "target", "The target", NAME_LIMIT),
        )
        self.record(
            "kpi_added",
            "kpi",
            kpi.id,
            f'Added the goal "{name}" to "{role["name"]}" for {quarter_label(*period)}, under "{group.goal.name}"',
        )
        return self.answer(status.HTTP_201_CREATED)

    def personal(self, workspace, body, name, period):
        """A goal of one person only: person_id, goal_id and weight in place of role_id."""
        access = self.access
        person = person_in(access, body)
        role = access.rolemap.roles[person["role_id"]]
        taken_for(workspace, person, name, period)
        weight = weight_in(body)
        room_for(workspace, person, weight, period)
        project, measure = measure_in(access, body)
        kpi = Kpi.objects.create(
            project=project,
            measure=measure,
            year=period[0],
            quarter=period[1],
            workspace=workspace,
            name=name,
            group=group_for(access, goal_in(workspace, body), role),
            person_id=person["id"],
            weight=weight,
            description=text_in(body, "description", "The description", TEXT_LIMIT),
            target=text_in(body, "target", "The target", NAME_LIMIT),
        )
        self.record(
            "kpi_added",
            "kpi",
            kpi.id,
            f'Added the goal "{name}" for {person["full_name"]} alone for {quarter_label(*period)}, '
            f'under "{kpi.group.goal.name}", '
            f"weight {kpi.weight}%",
        )
        return self.answer(status.HTTP_201_CREATED)


class KpiItemDetail(KpiEndpoint):
    """PATCH .../kpis/items/<id>/: change an individual goal; goal_id moves it under another company goal, and one
    with no role may be given one (role_id). DELETE: delete it for good, archived or not, with its marks."""

    @transaction.atomic
    def patch(self, request, slug, kpi_id):
        workspace, body = self.editing()
        kpi, role = goal_of(self.access, kpi_id)
        period = (kpi.year, kpi.quarter)
        still_open(workspace, period)
        owner = self.access.rolemap.active.get(kpi.person_id)
        if "name" in body:
            kpi.name = name_in(body, "name", NAME_LIMIT, "goal")
        if kpi.person_id:
            # A person's own goal: under a company goal by their role's department, with a weight of its own.
            if body.get("goal_id") and owner:
                kpi.group = group_for(
                    self.access, goal_in(workspace, body), self.access.rolemap.roles[owner["role_id"]]
                )
            kpi.weight = weight_in(body, kpi.weight)
            if owner:
                taken_for(workspace, owner, kpi.name, period, kpi)
                room_for(workspace, owner, kpi.weight, period, kpi)
        else:
            group, role = placed(self.access, body, role, kpi.group)
            kpi.group = group
            if role is not None:
                kpi.role_id = role["id"]
                taken_by(workspace, role, kpi.name, period, kpi)
        if "description" in body:
            kpi.description = text_in(body, "description", "The description", TEXT_LIMIT)
        if "target" in body:
            kpi.target = text_in(body, "target", "The target", NAME_LIMIT)
        by_hand = not kpi.measure
        kpi.project, kpi.measure = measure_in(self.access, body, kpi)
        if by_hand and kpi.measure:
            # Counted from now on: the marks given by hand no longer apply.
            KpiScore.objects.filter(kpi=kpi).delete()
        kpi.save(
            update_fields=[
                "name",
                "group",
                "role",
                "weight",
                "description",
                "target",
                "project",
                "measure",
                "updated_at",
            ]
        )
        self.record("kpi_changed", "kpi", kpi.id, f'Changed the goal "{kpi.name}"')
        return self.answer()

    @transaction.atomic
    def delete(self, request, slug, kpi_id):
        self.editing()
        kpi = Kpi.objects.filter(workspace=self.access.workspace, id=kpi_id).first()
        if kpi is None:
            raise TeamosError("This goal is not in the workspace.", code="not_found", status=404)
        role = self.access.rolemap.roles.get(kpi.role_id)
        if role is not None:
            own(self.access, role["id"], role["name"])
        allowed(self.access, kpi)
        marks = KpiScore.objects.filter(kpi=kpi).count()
        of = f' of "{role["name"]}"' if role else ""
        said = f'Deleted the goal "{kpi.name}"{of}' + (f", with {marks} mark(s)" if marks else "")
        self.record("kpi_deleted", "kpi", kpi.id, said)
        kpi.delete()
        return self.answer()


class KpiItemArchive(KpiEndpoint):
    """POST .../kpis/items/<id>/archive/: archive an individual goal. It is off its role's form and keeps its
    marks, until it is restored or deleted."""

    @transaction.atomic
    def post(self, request, slug, kpi_id):
        workspace, _ = self.editing()
        kpi, role = goal_of(self.access, kpi_id)
        still_open(workspace, (kpi.year, kpi.quarter))
        kpi.retired_at = timezone.now()
        kpi.save(update_fields=["retired_at", "updated_at"])
        of = f' of "{role["name"]}"' if role else ""
        self.record("kpi_archived", "kpi", kpi.id, f'Archived the goal "{kpi.name}"{of}')
        return self.answer()


class KpiItemRestore(KpiEndpoint):
    """POST .../kpis/items/<id>/restore/: bring an archived individual goal back. It returns to its role's form
    with the weight it had, when the form was not saved since."""

    @transaction.atomic
    def post(self, request, slug, kpi_id):
        workspace, _ = self.editing()
        kpi, role = goal_of(self.access, kpi_id, archived=True)
        period = (kpi.year, kpi.quarter)
        still_open(workspace, period)
        owner = self.access.rolemap.active.get(kpi.person_id)
        if role is not None:
            taken_by(workspace, role, kpi.name, period)
        if owner is not None:
            # A person's own goal comes back only if its name is free and it still fits in their 100%.
            taken_for(workspace, owner, kpi.name, period)
            room_for(workspace, owner, kpi.weight or 1, period)
        if kpi.group.retired_at is not None or kpi.group.goal.retired_at is not None:
            raise TeamosError(
                f'The company goal "{kpi.group.goal.name}" this goal was under was removed since. Delete the goal, '
                "and add it again under another company goal.",
                code="in_use",
                status=409,
            )
        kpi.retired_at = None
        kpi.save(update_fields=["retired_at", "updated_at"])
        self.record("kpi_restored", "kpi", kpi.id, f'Restored the goal "{kpi.name}"')
        return self.answer()


class KpiRoleForm(KpiEndpoint):
    """PUT .../kpis/roles/<role_id>/?year=&quarter=: the role's form of a quarter (today's when none is named).
    Body: kpis, a list of {kpi_id, weight} of that quarter's goals whose weights total 100, in the order they are
    shown; an empty list clears the form."""

    @transaction.atomic
    def put(self, request, slug, role_id):
        access, body = self.access, body_of(request)
        one_at_a_time("goals", access.workspace.id)
        role = access.rolemap.roles.get(role_id)
        if role is None:
            raise TeamosError("This role is not in the org chart, or it was retired.", code="not_found", status=404)
        own(access, role_id, role["name"])
        period = self.period()
        still_open(access.workspace, period)
        rows = body.get("kpis")
        if not isinstance(rows, list) or len(rows) > MAX_FORM:
            raise invalid("kpis", f"kpis: a list of up to {MAX_FORM} goals, each with its weight.")
        wanted, seen = [], set()
        for n, row in enumerate(rows, 1):
            if not isinstance(row, dict):
                raise invalid("kpis", f"Goal {n} must be an object with kpi_id and weight.")
            kpi_id, weight = id_in(row, "kpi_id", required=True), row.get("weight")
            if kpi_id in seen:
                raise invalid("kpis", f"Goal {n} is on the form twice.")
            seen.add(kpi_id)
            if not is_weight(weight):
                raise invalid("kpis", f"The weight of goal {n}: a whole number from 1 to 100.")
            wanted.append((kpi_id, weight))
        known = Kpi.objects.filter(workspace=access.workspace, id__in=seen, retired_at__isnull=True)
        known = {k.id: k for k in in_quarter(known, period)}
        if len(known) != len(seen):
            raise invalid(
                "kpis",
                f"One of the goals chosen was archived, or is not a goal of {quarter_label(*period)}: reload the "
                "page and choose again.",
            )
        # A goal is on the form of its own role only: goals are not shared between roles.
        for kpi_id, _ in wanted:
            if known[kpi_id].role_id != role_id:
                raise invalid(
                    "kpis",
                    f'"{known[kpi_id].name}" is not a goal of "{role["name"]}": a goal belongs to one role. Add a '
                    "new goal to this role instead.",
                    code="other_role",
                )
        total = sum(weight for _, weight in wanted)
        if wanted and total != 100:
            raise invalid(
                "kpis", f'The weights of "{role["name"]}" total {total}%: they must total 100%.', code="weights"
            )
        in_quarter(RoleKpi.objects.filter(workspace=access.workspace, role_id=role_id), period, "kpi__").delete()
        RoleKpi.objects.bulk_create(
            RoleKpi(workspace=access.workspace, role_id=role_id, kpi_id=kpi_id, weight=weight, position=position)
            for position, (kpi_id, weight) in enumerate(wanted)
        )
        said = ", ".join(f"{known[kpi_id].name} {weight}%" for kpi_id, weight in wanted) or "none"
        self.record(
            "kpi_form_set",
            "role",
            role_id,
            f'Set the goals of the role "{role["name"]}" for {quarter_label(*period)}: {said}',
        )
        return self.answer()


class KpiCopy(KpiEndpoint):
    """POST .../kpis/copy/?year=&quarter=: start a quarter from the goals of an earlier one. Body: from_year and
    from_quarter (left out: the latest earlier quarter that has goals). Each role's form, and each person's own
    goals, come as they are, with their weights, where the quarter has none for that role or person yet: what was
    set there already is left alone. Only the roles and people the reader may change the goals of."""

    @transaction.atomic
    def post(self, request, slug):
        workspace, body = self.editing()
        access, seat, period = self.access, seat_of(self.access), self.period()
        still_open(workspace, period)
        live = Kpi.objects.filter(workspace=workspace, retired_at__isnull=True)
        if body.get("from_year") or body.get("from_quarter"):
            source = quarter_in({"year": body.get("from_year"), "quarter": body.get("from_quarter")}, None)
        else:
            source = (
                live.filter(Q(year__lt=period[0]) | Q(year=period[0], quarter__lt=period[1]))
                .order_by("-year", "-quarter")
                .values_list("year", "quarter")
                .first()
            )
        if source is None or tuple(source) >= period:
            raise invalid(
                "from_quarter", f"There is no earlier quarter with goals to copy into {quarter_label(*period)}."
            )
        there = in_quarter(live, period)
        has_role = set(there.filter(role__isnull=False).values_list("role_id", flat=True))
        has_person = set(there.filter(person__isnull=False).values_list("person_id", flat=True))
        places = {row.kpi_id: row for row in in_quarter(RoleKpi.objects.filter(workspace=workspace), source, "kpi__")}
        copied, roles, people, left = 0, set(), set(), 0
        for kpi in in_quarter(live, source).select_related("group", "group__goal").order_by("created_at", "id"):
            if kpi.person_id:
                mine = kpi.person_id in access.rolemap.active and seat.manages_person(kpi.person_id)
                taken = kpi.person_id in has_person
            else:
                mine = kpi.role_id in access.rolemap.roles and seat.manages_role(kpi.role_id)
                taken = kpi.role_id in has_role
            gone = kpi.group.retired_at is not None or kpi.group.goal.retired_at is not None
            if not mine:
                continue
            if taken or gone:
                left += 1
                continue
            old = kpi.id
            kpi.pk, kpi.year, kpi.quarter = None, period[0], period[1]
            kpi._state.adding = True
            kpi.save(force_insert=True)
            if old in places:
                place = places[old]
                RoleKpi.objects.create(
                    workspace=workspace, role_id=place.role_id, kpi=kpi, weight=place.weight, position=place.position
                )
            copied += 1
            (people if kpi.person_id else roles).add(kpi.person_id or kpi.role_id)
        if not copied:
            why = (
                f"{quarter_label(*period)} already has goals for every role and person you may set them for"
                if left
                else f"{quarter_label(*source)} has no goals you may copy"
            )
            raise TeamosError(f"Nothing was copied: {why}.", code="nothing_to_copy", status=409)
        done = (
            f"Copied {copied} goal(s) of {quarter_label(*source)} into {quarter_label(*period)}: "
            f"{len(roles)} role(s), {len(people)} person(s) with goals of their own"
        )
        if left:
            done += (
                f"; {left} left out, where {quarter_label(*period)} had goals already or the company goal was removed"
            )
        self.record("kpi_quarter_copied", "workspace", workspace.id, done)
        return self.answer(status.HTTP_201_CREATED, done=f"{done}.")


class KpiPersonScores(KpiEndpoint):
    """GET .../kpis/people/<person_id>/scores/?year=&quarter=: the person's form with their marks of a quarter
    (today's when none is named). PUT: the marks of the goals marked by hand, from their line manager or an admin.
    Body: year, quarter, and scores, a list of {kpi_id, mark (not_met, met or exceeded; null takes the mark away),
    note}."""

    def get(self, request, slug, person_id):
        year, quarter = quarter_in(request.query_params, workspace_today(self.access.workspace))
        return Response(scorecard(self.access, person_id, year, quarter), status=status.HTTP_200_OK)

    @transaction.atomic
    def put(self, request, slug, person_id):
        access, body, seat = self.access, body_of(request), seat_of(self.access)
        person = access.rolemap.active.get(person_id)
        if person is None:
            raise TeamosError("This person is not in the org chart today.", code="not_found", status=404)
        if not seat.marks_person(person_id):
            raise TeamosError(
                f"You may not mark {person['full_name']}: a person is marked by those above them in the org "
                "chart, by the instance admin and by admins of the workspace.",
                code="not_allowed",
                status=403,
            )
        today = workspace_today(access.workspace)
        year, quarter = quarter_in(body, today)
        if (year, quarter) > quarter_of(today):
            raise invalid("quarter", f"{quarter_label(year, quarter)} has not begun: mark a quarter that has.")
        rows = body.get("scores")
        if not isinstance(rows, list):
            raise invalid("scores", "scores: a list of {kpi_id, mark, note}.")
        form = {row["kpi_id"]: row for row in Forms(access.workspace, [person], (year, quarter)).of(person)}
        changed = []
        for n, row in enumerate(rows, 1):
            if not isinstance(row, dict):
                raise invalid("scores", f"Mark {n} must be an object with kpi_id and mark.")
            kpi_id = id_in(row, "kpi_id", required=True)
            if kpi_id not in form:
                raise invalid(
                    "scores",
                    f"Mark {n} is for a goal that is not on {person['full_name']}'s form of "
                    f"{quarter_label(year, quarter)}.",
                )
            mark, name = row.get("mark"), form[kpi_id]["name"]
            if form[kpi_id]["measured"]:
                raise invalid("scores", f'"{name}" is marked from work items: it is not marked by hand.')
            if mark in (None, ""):
                gone, _ = KpiScore.objects.filter(
                    person_id=person_id, kpi_id=kpi_id, year=year, quarter=quarter
                ).delete()
                if gone:
                    changed.append(f"{name}: mark removed")
                continue
            if mark not in MARK_KEYS:
                raise invalid("scores", f'The mark of "{name}": not met, met or exceeded.')
            KpiScore.objects.update_or_create(
                workspace=access.workspace,
                person_id=person_id,
                kpi_id=kpi_id,
                year=year,
                quarter=quarter,
                defaults={
                    "mark": MARK_KEYS.index(mark),
                    "note": text_in(row, "note", "The note", TEXT_LIMIT),
                    "scored_by": access.user,
                },
            )
            changed.append(f"{name}: {MARKS[mark].lower()}")
        if changed:
            self.record(
                "kpi_scored",
                "person",
                person_id,
                f"Marked {person['full_name']} for {quarter_label(year, quarter)}: " + ", ".join(changed),
            )
        return Response(scorecard(access, person_id, year, quarter, seat), status=status.HTTP_200_OK)


class KpiMeasureFields(KpiEndpoint):
    """GET .../kpis/measure-fields/: the projects a goal can be marked from. ?project=<id>: that project's fields,
    labels and the words of each choice of a measure."""

    def get(self, request, slug):
        seat_of(self.access).require_library()
        projects = list(measure_projects(self.access))
        out = {"projects": [{"id": p.id, "name": p.name} for p in projects]}
        project_id = request.query_params.get("project")
        if project_id:
            project = next((p for p in projects if str(p.id) == project_id), None)
            if project is None:
                raise TeamosError(
                    "This project is not in the workspace, it was archived, or you are not a member of it.",
                    "not_found",
                    404,
                )
            out.update(kpi_measures.choices(project))
        return Response(out, status=status.HTTP_200_OK)


class KpiMeasurePreview(KpiEndpoint):
    """POST .../kpis/measure-preview/: what a measure counts in a quarter, before it is saved. Body: project_id,
    measure, year and quarter (today's when left out). Answers the people it counts something for, how many work
    items it counted and how many of them name nobody in the org chart."""

    def post(self, request, slug):
        workspace, body = self.editing()
        project, measure = measure_in(self.access, {**body, "measure": body.get("measure") or {}})
        year, quarter = quarter_in(body, workspace_today(workspace))
        rolemap = self.access.rolemap
        counting = kpi_measures.Counting(workspace, rolemap, project, measure, year, quarter)
        rows = []
        # A measure for everyone has one figure, the team's; otherwise a figure a person.
        everyone = counting.team is not None
        for person_id in [None] if everyone else counting.by_person:
            found = counting.result(person_id)
            rows.append(
                {
                    "id": person_id or kpi_measures.EVERYONE,
                    "full_name": "Everyone with this goal" if everyone else rolemap.active[person_id]["full_name"],
                    "figure": found["figure"],
                    "mark": MARK_KEYS[found["mark"]] if found["mark"] is not None else None,
                }
            )
        rows.sort(key=lambda row: (row["full_name"] or "").lower())
        return Response(
            {
                "label": quarter_label(year, quarter),
                "counted": counting.counted,
                "unmatched": counting.unmatched,
                "rows": rows,
                "marks": MARKS,
            },
            status=status.HTTP_200_OK,
        )


class KpiPersonWorkItems(KpiEndpoint):
    """GET .../kpis/people/<person_id>/work-items/?kpi=<id>&year=&quarter=: the work items behind a person's mark
    of a measured goal. Read by whoever reads the person's marks and is a member of the goal's project."""

    SHOWN = 200

    def get(self, request, slug, person_id):
        access, seat = self.access, seat_of(self.access)
        if person_id not in access.rolemap.active or not seat.reads_person(person_id):
            raise TeamosError(
                "A person's marks are read by them, by those above them in the org chart, by the instance admin and by "
                "admins of the workspace.",
                code="not_allowed",
                status=403,
            )
        kpi = one_of_ours(Kpi, access.workspace, id_in(request.query_params, "kpi"), "goal")
        year, quarter = quarter_in(request.query_params, workspace_today(access.workspace))
        if not kpi.measure or kpi.project is None:
            raise TeamosError("This goal is marked by hand: no work items are counted for it.", "invalid", 400)
        if not visible_projects(access.user, access.workspace).filter(id=kpi.project_id).exists():
            raise TeamosError(
                f'You are not a member of the project "{kpi.project.name}", so its work items are not shown.',
                code="not_allowed",
                status=403,
            )
        counting = kpi_measures.counting(access.workspace, access.rolemap, kpi, year, quarter)
        if counting is None:
            raise TeamosError("This goal's project was archived or removed: nothing is counted for it.", "invalid", 400)
        # Only the work items the reader could open in Plane (a guest of the project may see just their own).
        mine = set(
            visible_work_items(access.user, access.workspace)
            .filter(project_id=kpi.project_id)
            .values_list("id", flat=True)
        )
        rows = [row for row in counting.work_items(person_id, kpi.project) if row["id"] in mine]
        return Response(
            {
                "project": {"id": kpi.project_id, "name": kpi.project.name},
                "work_items": rows[: self.SHOWN],
                "more": max(0, len(rows) - self.SHOWN),
            },
            status=status.HTTP_200_OK,
        )
