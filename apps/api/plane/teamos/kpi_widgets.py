# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""The marks of the individual goals (kpis.py) on a dashboard: three widget kinds added to widgets.KINDS.

    kpi_score      one figure: the total of a person, a role, a department or everyone in a quarter, from 0 to 2
    kpi_scorecard  a row per individual goal of a person's or a role's form, with the mark and the total
    kpi_people     a row per person: their total and each department goal's part of it

They count marks, not work items, so they take no filters and ignore the dashboard's project. Whoever looks
sees what the KPIs page shows them: their own scores, those of the people under them, and an admin everyone's.
The people left out are counted (hidden), never named.
"""

from django.core.exceptions import ValidationError

from .kpis import (
    MARK_KEYS,
    MARKS,
    Forms,
    Results,
    mark_of,
    quarter_before,
    quarter_label,
    quarter_of,
    seat_of,
    total_of,
)
from .models import GoalStatus, GoalWorkItem, Kpi, KpiGoal, KpiGroup, KpiScore
from .permissions import workspace_today
from .rolemap import RoleMap
from .widgets import Kind, Option, register, yes_no

NOT_IN_CHART = "You are not in the org chart, so you have no goals of your own."
NO_COMPANY_GOALS = "There are no company goals to show: add one on the KPIs page."
GONE = "What this widget was set to show is no longer in the workspace: edit the widget and choose again."


def rolemap_of(workspace):
    return RoleMap.load(workspace.id, workspace_today(workspace))


# ---- the choices that depend on the workspace ------------------------------------------------------------
def whose_choices(*kinds):
    """workspace -> the roles, departments and people among kinds, in that order, from one reading of the org
    chart."""

    def choices(workspace):
        rolemap, out = rolemap_of(workspace), ()
        if "role" in kinds:
            roles = sorted(rolemap.roles.values(), key=lambda r: r["name"].lower())
            out += tuple((f"role:{r['id']}", f"Role: {r['name']}") for r in roles)
        if "department" in kinds:
            departments = sorted(rolemap.departments.values(), key=lambda d: d["name"].lower())
            out += tuple((f"department:{d['id']}", f"Department: {d['name']}") for d in departments)
        if "person" in kinds:
            people = sorted(rolemap.active.values(), key=lambda p: (p["full_name"] or "").lower())
            out += tuple((f"person:{p['id']}", p["full_name"]) for p in people)
        return out

    return choices


def group_choices(workspace):
    groups = KpiGroup.objects.filter(workspace=workspace, retired_at__isnull=True).order_by("name")
    return tuple((f"group:{g.id}", f"Department goal: {g.name}") for g in groups)


def kpi_choices(workspace):
    """The department goals, and the goals of the quarter today is in. A goal chosen here is followed by its name
    into the other quarters a widget shows, as every quarter has its own goals (ADR 0040)."""
    year, quarter = quarter_of(workspace_today(workspace))
    kpis = Kpi.objects.filter(workspace=workspace, retired_at__isnull=True, year=year, quarter=quarter)
    return group_choices(workspace) + tuple((f"kpi:{k.id}", k.name) for k in kpis.order_by("name"))


def quarter_choices(workspace):
    """The eight quarters up to today's, and any before them that has a mark given by hand."""
    year, quarter = quarter_of(workspace_today(workspace))
    rows = set(KpiScore.objects.filter(workspace=workspace).values_list("year", "quarter").distinct())
    for _ in range(8):
        rows.add((year, quarter))
        year, quarter = quarter_before(year, quarter)
    return tuple((f"{year}-{quarter}", quarter_label(year, quarter)) for year, quarter in sorted(rows, reverse=True))


QUARTER = Option(
    "quarter", "Quarter", (("this", "This quarter"), ("last", "Last quarter")), "this", source=quarter_choices
)
WHOSE_ANY = Option(
    "whose",
    "Whose",
    (("me", "The person looking"), ("everyone", "Everyone")),
    "me",
    "Each reader sees only the marks they may read.",
    source=whose_choices("role", "department", "person"),
)
WHOSE_ONE = Option(
    "whose",
    "Whose",
    (("me", "The person looking"),),
    "me",
    "A role shows the average of the people holding it.",
    source=whose_choices("role", "person"),
)
WHOSE_MANY = Option(
    "whose",
    "Whose",
    (("everyone", "Everyone"),),
    "everyone",
    source=whose_choices("role", "department"),
)
WHICH = Option("kpi", "Goals", (("all", "All of the form"),), "all", source=kpi_choices)
GROUP = Option("kpi", "Department goal", (("all", "All department goals"),), "all", source=group_choices)
MARK = Option("mark", "Only", (("all", "Everyone"), *MARKS.items()), "all")
COMPARE = yes_no("compare", "Compare with the quarter before")
SIZE = Option("limit", "People at most", ((5, "5"), (10, "10"), (20, "20"), (50, "50")), 20)


# ---- reading a widget's settings ---------------------------------------------------------------------------
def quarter_in(workspace, config):
    year, quarter = quarter_of(workspace_today(workspace))
    choice = config.get("quarter") or "this"
    if choice == "last":
        return quarter_before(year, quarter)
    if choice != "this":
        try:
            named_year, named_quarter = (int(part) for part in choice.split("-"))
            return named_year, named_quarter
        except ValueError:
            pass
    return year, quarter


def people_in(rolemap, seat, whose):
    """(the people a widget is about, as the role map has them; a note when there are none to name)."""
    kind, _, key = (whose or "me").partition(":")
    active = rolemap.active
    if kind == "me":
        return ([active[seat.me]] if seat.me in active else []), (None if seat.me else NOT_IN_CHART)
    if kind == "everyone":
        return list(active.values()), None
    found = None
    if kind == "person":
        found = [p for p in active.values() if str(p["id"]) == key]
    elif kind == "role":
        found = [p for p in active.values() if str(p["role_id"]) == key]
        found = found if any(str(r) == key for r in rolemap.roles) else None
    elif kind == "department":
        found = [p for p in active.values() if str(rolemap.roles[p["role_id"]]["department_id"]) == key]
        found = found if any(str(d) == key for d in rolemap.departments) else None
    if not found and (found is None or kind == "person"):
        return [], GONE
    return found, None


def picked(form, which, name=None):
    """The rows of a form a widget counts: all, one group's, or one goal: the one chosen, or in another quarter
    the goal of the same name (name, in lower case)."""
    kind, _, key = (which or "all").partition(":")
    if kind == "group":
        return [row for row in form if str(row["group"]["id"]) == key]
    if kind == "kpi":
        return [row for row in form if str(row["kpi_id"]) == key or (name and row["name"].lower() == name)]
    return form


def name_of(workspace, which):
    """The name, in lower case, of the one goal a widget is set on; None when it is set on something else."""
    kind, _, key = (which or "all").partition(":")
    if kind != "kpi":
        return None
    try:
        name = Kpi.objects.filter(workspace=workspace, id=key).values_list("name", flat=True).first()
    except (ValueError, ValidationError):
        return None
    return name.lower() if name else None


def person_total(person, forms, results, which="all", name=None):
    return results.total(person["id"], picked(forms.of(person), which, name))


def mean(values):
    values = [value for value in values if value is not None]
    return round(sum(values) / len(values), 2) if values else None


class Reading:
    """What a goal widget reads for whoever is looking: the people it is about that they may read, and the forms."""

    def __init__(self, access, config):
        self.workspace, self.rolemap, self.seat = access.workspace, access.rolemap, seat_of(access)
        people, self.note = people_in(self.rolemap, self.seat, config.get("whose"))
        self.people = [p for p in people if self.seat.reads_person(p["id"])]
        self.hidden = len(people) - len(self.people)
        self.year, self.quarter = quarter_in(self.workspace, config)
        self.forms = self.forms_of(self.year, self.quarter)
        self.name = name_of(self.workspace, config.get("kpi"))

    def forms_of(self, year, quarter):
        """The goals these people had in a quarter: every quarter has its own."""
        return Forms(self.workspace, self.people, (year, quarter))

    def scores(self, year=None, quarter=None):
        ids = [p["id"] for p in self.people]
        return Results(self.workspace, self.rolemap, year or self.year, quarter or self.quarter, ids)

    def said(self):
        return {
            "quarter": quarter_label(self.year, self.quarter),
            "hidden_people": self.hidden,
            "hidden_projects": 0,
            "note": self.note,
            "marks": MARKS,
        }


# ---- KPI score: one figure ---------------------------------------------------------------------------------
def score_data(access, config):
    reading = Reading(access, config)
    which = config.get("kpi") or "all"

    def figure(year, quarter):
        scores = reading.scores(year, quarter)
        forms = reading.forms if (year, quarter) == (reading.year, reading.quarter) else reading.forms_of(year, quarter)
        totals = [person_total(p, forms, scores, which, reading.name) for p in reading.people]
        return mean(totals), sum(1 for total in totals if total is not None)

    value, counted = figure(reading.year, reading.quarter)
    before = None
    if config.get("compare"):
        before = figure(*quarter_before(reading.year, reading.quarter))[0]
    return {
        "value": value,
        "mark": mark_of(value),
        "before": before,
        "compared": bool(config.get("compare")),
        "people": counted,
        **reading.said(),
    }


# ---- KPI scorecard: a row per KPI ----------------------------------------------------------------------------
def scorecard_data(access, config):
    reading = Reading(access, config)
    scores = reading.scores()
    role_ids = {p["role_id"] for p in reading.people}
    rows = []
    # One form: a person's, or the role's that everyone it is about holds.
    form = reading.forms.roles.get(next(iter(role_ids)), []) if len(role_ids) == 1 else []
    if len(reading.people) == 1:
        # One person: their own goals too.
        form = reading.forms.of(reading.people[0])
    for row in form:
        points = mean(scores.points(p["id"], row) for p in reading.people)
        rows.append(
            {
                "kpi_id": row["kpi_id"],
                "name": row["name"],
                "target": row["target"],
                "group": row["group"]["name"],
                "goal": row["goal"]["name"],
                "weight": row["weight"],
                "how": row["how"],
                # The mark as points from 0 to 2: one person's, or the mean of the people holding the role.
                "points": points,
                "mark": mark_of(points),
                "weighted": round(row["weight"] * points / 100, 2) if points is not None else None,
            }
        )
    total = total_of((row["weight"], row["points"]) for row in rows)
    names = [p["full_name"] for p in reading.people]
    return {
        "rows": rows,
        "total": total,
        "mark": mark_of(total),
        "scored": sum(1 for row in rows if row["points"] is not None),
        "of": names,
        **reading.said(),
    }


# ---- KPI scores by person: a row per person ---------------------------------------------------------------------
def people_data(access, config):
    reading = Reading(access, config)
    scores = reading.scores()
    which, only = config.get("kpi") or "all", config.get("mark") or "all"
    rows = []
    for person in reading.people:
        form = picked(reading.forms.of(person), which, reading.name)
        total = scores.total(person["id"], form)
        if total is None or (only != "all" and mark_of(total) != only):
            continue
        groups = {}
        for row in form:
            groups.setdefault(row["group"]["name"], []).append((row["weight"], scores.points(person["id"], row)))
        rows.append(
            {
                "id": person["id"],
                "name": person["full_name"],
                "role": reading.rolemap.roles[person["role_id"]]["name"],
                "total": total,
                "mark": mark_of(total),
                "groups": [{"name": name, "value": total_of(pairs)} for name, pairs in sorted(groups.items())],
            }
        )
    rows.sort(key=lambda row: (-row["total"], row["name"].lower()))
    limit = config["limit"]
    return {"rows": rows[:limit], "more": max(0, len(rows) - limit), **reading.said()}


# ---- Company goals progress: a row per company goal -------------------------------------------------------------
# A company goal is on track when at least this share of the people marked under it met or exceeded, and at risk
# from the second share up; under that it is behind. People with no mark yet are left out of the share.
ON_TRACK, AT_RISK = 0.7, 0.4
STATES = {"on_track": "On track", "at_risk": "At risk", "behind": "Behind", "no_marks": "No marks yet"}
SHOW = Option("show", "Show", (("open", "Open goals"), ("all", "All goals")), "open")
MET_UP = ("met", "exceeded")


def state_of(marks):
    """The state of a company goal from the marks of its people: marks is a list of marks, None for no mark."""
    marked = [mark for mark in marks if mark is not None]
    if not marked:
        return "no_marks"
    share = sum(1 for mark in marked if mark in MET_UP) / len(marked)
    return "on_track" if share >= ON_TRACK else "at_risk" if share >= AT_RISK else "behind"


def progress_data(access, config):
    """Each company goal with how the people working towards it did in a quarter. A person counts once a company
    goal, by the weighted total of the goals they hold under it; the rows behind every figure come with it, so the
    page opens them without asking again. Someone who is no admin gets their own company goals (ADR 0045): those
    that they, or the people whose marks they may read, hold a goal under in that quarter."""
    reading = Reading(access, config)
    scores, roles, departments = reading.scores(), reading.rolemap.roles, reading.rolemap.departments
    goals = KpiGoal.objects.filter(workspace=reading.workspace, retired_at__isnull=True).order_by("name")
    if config.get("show") != "all":
        goals = goals.filter(status=GoalStatus.OPEN)
    goals = list(goals)
    under = {goal.id: [] for goal in goals}  # {company goal id: its people, each with their goals under it}
    overall = []  # each person with a form: their total over all of it
    for person in reading.people:
        form = reading.forms.of(person)
        if not form:
            continue
        role = roles[person["role_id"]]
        who = {"id": person["id"], "name": person["full_name"], "role": role["name"]}
        total = scores.total(person["id"], form)
        overall.append({**who, "total": total, "mark": mark_of(total)})
        mine = {}
        for row in form:
            found = scores.of(person["id"], row)
            mine.setdefault(row["goal"]["id"], []).append(
                {
                    "name": row["name"],
                    "weight": row["weight"],
                    "how": row["how"],
                    "figure": found["figure"],
                    "points": found["mark"],
                    "mark": MARK_KEYS[found["mark"]] if found["mark"] is not None else None,
                }
            )
        for goal_id, rows in mine.items():
            if goal_id in under:
                part = total_of((row["weight"], row["points"]) for row in rows)
                under[goal_id].append({**who, "total": part, "mark": mark_of(part), "goals": rows})
    if not access.sees_everyone:
        goals = [goal for goal in goals if under[goal.id]]
    kpis = Kpi.objects.filter(workspace=reading.workspace, retired_at__isnull=True, group__goal__in=goals)
    kpis = kpis.filter(year=reading.year, quarter=reading.quarter)
    held, places = {}, {}
    for goal_id, role_id, person_id in kpis.values_list("group__goal_id", "role_id", "person_id"):
        held[goal_id] = held.get(goal_id, 0) + 1
        owner = reading.rolemap.active.get(person_id)
        role = roles.get(role_id or (owner["role_id"] if owner else None))
        department = departments.get(role["department_id"]) if role else None
        if department:
            places.setdefault(goal_id, set()).add(department["name"])
    linked, done = {}, {}
    for goal_id, group in GoalWorkItem.objects.filter(goal__in=goals).values_list("goal_id", "issue__state__group"):
        linked[goal_id] = linked.get(goal_id, 0) + 1
        done[goal_id] = done.get(goal_id, 0) + (group == "completed")
    rows = []
    for goal in goals:
        people = sorted(under[goal.id], key=lambda p: (-(p["total"] if p["total"] is not None else -1), p["name"]))
        marks = [p["mark"] for p in people]
        rows.append(
            {
                "id": goal.id,
                "name": goal.name,
                "status": goal.status,
                "target_date": goal.target_date,
                "departments": sorted(places.get(goal.id, ())),
                "goal_count": held.get(goal.id, 0),
                "state": state_of(marks),
                "counts": {key: marks.count(key) for key in MARK_KEYS} | {"none": marks.count(None)},
                "people": people,
                "work_items": {"linked": linked.get(goal.id, 0), "completed": done.get(goal.id, 0)},
            }
        )
    overall.sort(key=lambda p: p["name"].lower())
    return {
        "goals": rows,
        "states": STATES,
        "people": overall,
        **reading.said(),
        "note": reading.note or (None if rows else nothing_said(access, reading)),
    }


def nothing_said(access, reading):
    """Why the widget lists no company goal, for whoever is looking."""
    if access.sees_everyone:
        return NO_COMPANY_GOALS
    if reading.seat.me is None:
        return NOT_IN_CHART
    whose = "You and the people under you have" if reading.seat.under else "You have"
    return f"{whose} no goals under a company goal in {quarter_label(reading.year, reading.quarter)}."


for _kind in (
    Kind(
        key="goal_progress",
        label="Company goals progress",
        description="A row for each company goal: how many of the people working towards it exceeded, met or did "
        "not meet their goals under it in a quarter, and whether it is on track. Click a figure to see who.",
        width=12,
        height=4,
        data=progress_data,
        options=(WHOSE_MANY, QUARTER, SHOW),
        filters=False,
    ),
    Kind(
        key="kpi_score",
        label="Goals score",
        description="One figure of the goals for the roles: the total of a person, a role, a department or everyone "
        "in a quarter, from 0 to 2, with its mark, against the quarter before if you like.",
        width=3,
        height=1,
        data=score_data,
        options=(WHOSE_ANY, WHICH, QUARTER, COMPARE),
        filters=False,
    ),
    Kind(
        key="kpi_scorecard",
        label="Goals scorecard",
        description="A row for each goal of a person's or a role's form: its department goal, company "
        "goal, target and weight, the mark in a quarter and what it adds to the total.",
        width=12,
        height=3,
        data=scorecard_data,
        options=(WHOSE_ONE, QUARTER),
        filters=False,
    ),
    Kind(
        key="kpi_people",
        label="Goals marks by person",
        description="A row for each person with a mark in a quarter: their total, its mark and each department "
        "goal's part of it, the highest first.",
        width=12,
        height=3,
        data=people_data,
        options=(WHOSE_MANY, GROUP, MARK, QUARTER, SIZE),
        filters=False,
    ),
):
    register(_kind)
