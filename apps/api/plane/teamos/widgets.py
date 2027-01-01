# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""What a dashboard's widgets show, counted from Plane's own tables when they are shown, for the person looking.

The counting is a query on Plane's tables, with no copy of them, and the same rule as Plane's own work item list
(IssueViewSet.list): visible_work_items() is what the viewer could open in Plane. The instance admin and an admin
of the workspace are counted all of it; anyone else only the work items assigned to them, and is the only person
a chart, a ranking or a table by assignee names (counted_work_items(), assignments(); ADR 0043). A dashboard
shared with the workspace therefore shows each person their own figures, unless an admin set it to count everyone's
work items (Dashboard.counts_everyone, looking_at(); ADR 0047). A dashboard counts one project, picked
when it is made (Dashboard.project), or all the projects of whoever is looking: its widgets do not pick their own.
A dashboard on a project the viewer is not in counts nothing for them, and says so, without naming it.

A widget's kind (KINDS) says which settings it takes (its options, each a list of choices the editor offers),
checks them (Kind.clean) and counts (data). Every kind that counts work items takes the same filters
(clean_filters, filtered). The kinds are the Number (a tile), the Bar chart (shares by state and priority, workload
by assignee), the Line chart (created and completed, completed by project, per day, week or month), the Table (by
project), the Work item list (the work items behind a tile), the Leaderboard (who has the most, or the fewest) and
Modules by assignee (how far each module is, and each person's share of it). The company's own fields are counted
as well (widget_fields.py, ADR 0046): the bars and a table's rows may be the values of a field, and every counting
kind takes conditions on fields with its filters. The Checklist counts several choice fields side by side
(widget_checks.py), and the Work item list shows the columns chosen (widget_lists.py).

A figure is a measure of the work items (MEASURES): how many there are, how many were completed, and the time they
spent in progress, read from Plane's own record of state changes. So a KPI is an ordinary dashboard of these
widgets pointed at a project, with no widget, page or table of its own: the Number compares its measure with the
period before, the Leaderboard ranks people by it, the Table puts the measures in columns and the Line chart draws
them over time. A widget's title, and the label of each figure it shows (Kind.
figures: a table's columns, a chart's lines), are what its readers read, in the company's own words.
Another module may add its own kinds with register().
"""

from collections import defaultdict

import copy
import datetime
from dataclasses import dataclass, field
from typing import Callable
from zoneinfo import ZoneInfo

from dateutil.relativedelta import relativedelta
from django.db.models import Case, Count, Exists, F, FilteredRelation, IntegerField, Min, OuterRef, Q, Value, When
from django.db.models.functions import Lower, TruncDate, TruncMonth, TruncWeek
from django.utils import timezone

from . import widget_checks, widget_fields, widget_lists
from .errors import TeamosError
from .permissions import workspace_today
from .field_values import person_name
from .models import FieldValue
from .plane import (
    ROLE,
    Issue,
    IssueActivity,
    IssueAssignee,
    IssueLabel,
    Module,
    ModuleIssue,
    Project,
    ProjectMember,
    State,
    User,
)

GROUPS = ("backlog", "unstarted", "started", "completed", "cancelled")
OPEN_GROUPS = ("backlog", "unstarted", "started")
PRIORITIES = ("urgent", "high", "medium", "low", "none")
GROUP_WORDS = {"backlog": "Backlog", "unstarted": "Todo", "started": "In progress", "completed": "Done"}
GROUP_WORDS["cancelled"] = "Cancelled"
PRIORITY_WORDS = {"urgent": "Urgent", "high": "High", "medium": "Medium", "low": "Low", "none": "None"}
# id: (label, days, months), counted back from now on when a work item was created.
PERIODS = {
    "all": ("All time", None, None),
    "7d": ("Last 7 days", 7, None),
    "30d": ("Last 30 days", 30, None),
    "90d": ("Last 90 days", 90, None),
    "6m": ("Last 6 months", None, 6),
    "12m": ("Last 12 months", None, 12),
}
ASSIGNEES = {"anyone": "Anyone", "me": "Assigned to the person looking", "nobody": "Nobody"}
NO_PROJECTS = "You are not a member of any project in this workspace, so there are no work items to count."


def invalid(field, message):
    return TeamosError(message, code="invalid", status=400, fields={field: message})


# ---- what the viewer may see ------------------------------------------------------------------------
def memberships(user, workspace):
    """The user's active project memberships in the workspace, of projects that are not archived."""
    return ProjectMember.objects.filter(
        workspace=workspace, member=user, is_active=True, project__archived_at__isnull=True
    )


def visible_projects(user, workspace):
    """The projects whose work items the user may read, by name: those they are an active member of."""
    return Project.objects.filter(id__in=memberships(user, workspace).values("project_id")).order_by("name")


def visible_work_items(user, workspace):
    """The work items the user could open in Plane, by Plane's own list rule (IssueViewSet.list): those of the
    projects they are an active member of, as Plane lists them (Issue.issue_objects: not archived, not drafts,
    not in triage); in a project where they are a guest and guests do not see everything
    (guest_view_all_features off), only those they created."""
    member = memberships(user, workspace)
    limited = member.filter(role=ROLE.GUEST.value, project__guest_view_all_features=False)
    full = member.exclude(id__in=limited.values("id"))
    return Issue.issue_objects.filter(workspace=workspace, project__deleted_at__isnull=True).filter(
        Q(project_id__in=full.values("project_id")) | Q(project_id__in=limited.values("project_id"), created_by=user)
    )


def counted_work_items(access):
    """The work items the dashboards count for this viewer (ADR 0043): all those they could open in Plane for the
    instance admin and an admin of the workspace, and for anyone else only those assigned to them, unless the
    dashboard counts everyone's (looking_at())."""
    items = visible_work_items(access.user, access.workspace)
    if access.counts_everyone:
        return items
    own = IssueAssignee.objects.filter(workspace=access.workspace, assignee=access.user, deleted_at__isnull=True)
    return items.filter(id__in=own.values("issue_id"))


def looking_at(access, dashboard):
    """The viewer's access as this dashboard counts for them: on one an admin set to count everyone's work items
    (ADR 0047), all those of its project they could open in Plane. Never more than that, and never a KPI mark."""
    if not dashboard.counts_everyone or access.counts_everyone:
        return access
    access = copy.copy(access)
    access.everyones_work = True
    return access


# ---- the filters every counting kind takes ----------------------------------------------------------
def a_list(config, key, allowed, what):
    value = config.get(key) or []
    if not isinstance(value, list) or any(item not in allowed for item in value):
        raise invalid(key, f"{what}: choose from {', '.join(allowed)}.")
    return [item for item in allowed if item in value]


def clean_filters(workspace, config, strict=True):
    """The filters of a widget that counts work items, checked: state groups and priorities (none: all), period,
    assignee, overdue, and the conditions on the company's fields (where). Which projects it counts is its
    dashboard's (Dashboard.project), not its own: data() adds them."""
    period = config.get("period") or "all"
    if not isinstance(period, str) or period not in PERIODS:
        raise invalid("period", f"Period: choose one of {', '.join(PERIODS)}.")
    assignee = config.get("assignee") or "anyone"
    if not isinstance(assignee, str) or assignee not in ASSIGNEES:
        raise invalid("assignee", f"Assignee: choose one of {', '.join(ASSIGNEES)}.")
    overdue = config.get("overdue", False)
    if not isinstance(overdue, bool):
        raise invalid("overdue", "Overdue only must be true or false.")
    match = config.get("match") or "all"
    if not isinstance(match, str) or match not in widget_fields.MATCHES:
        raise invalid("match", f"Only where: choose one of {', '.join(widget_fields.MATCHES)}.")
    return {
        "state_groups": a_list(config, "state_groups", GROUPS, "State groups"),
        "priorities": a_list(config, "priorities", PRIORITIES, "Priorities"),
        "period": period,
        "assignee": assignee,
        "overdue": overdue,
        "where": widget_fields.clean_where(workspace, config, strict),
        "match": match,
    }


def period_start(period, now=None):
    _, days, months = PERIODS[period]
    now = now or timezone.now()
    if days:
        return now - datetime.timedelta(days=days)
    if months:
        return now - relativedelta(months=months)
    return None


def filtered(access, config):
    """(the work items the widget counts for this viewer, how many of its projects the viewer is not in)."""
    items = counted_work_items(access)
    hidden = 0
    if config.get("projects"):
        mine = {str(i) for i in visible_projects(access.user, access.workspace).values_list("id", flat=True)}
        hidden = sum(1 for project in config["projects"] if project not in mine)
        items = items.filter(project_id__in=config["projects"])
    if config["state_groups"]:
        items = items.filter(state__group__in=config["state_groups"])
    if config["priorities"]:
        items = items.filter(priority__in=config["priorities"])
    start = period_start(config["period"])
    if start:
        items = items.filter(created_at__gte=start)
    assigned = IssueAssignee.objects.filter(workspace=access.workspace, deleted_at__isnull=True)
    if config["assignee"] == "me":
        items = items.filter(id__in=assigned.filter(assignee=access.user).values("issue_id"))
    elif config["assignee"] == "nobody":
        items = items.exclude(id__in=assigned.values("issue_id"))
    if config["overdue"]:
        items = items.filter(target_date__lt=workspace_today(access.workspace), state__group__in=OPEN_GROUPS)
    if config.get("where"):
        items = widget_fields.matching(items, access.workspace, config["where"], config.get("match", "all"))
    return items, hidden


def scoped(access, config):
    """(the work items, and what the answer says besides its figures: how many of its projects the viewer is not
    in, and a note when the viewer is in no project at all)."""
    items, hidden = filtered(access, config)
    no_projects = not memberships(access.user, access.workspace).exists()
    return items, {"hidden_projects": hidden, "note": NO_PROJECTS if no_projects else None}


def projects_in_scope(access, config):
    """The viewer's projects the widget counts: those it names that are theirs, or all of theirs."""
    projects = visible_projects(access.user, access.workspace)
    return projects.filter(id__in=config["projects"]) if config.get("projects") else projects


def assignments(items, access):
    """The live assignee rows of these work items. For a viewer who is shown their own figures only (ADR 0043),
    their own rows: someone assigned to the same work item is not a bar, a row or a rank of theirs."""
    rows = IssueAssignee.objects.filter(issue_id__in=items.values("id"), deleted_at__isnull=True)
    return rows if access.counts_everyone else rows.filter(assignee=access.user)


def unassigned(items):
    return items.filter(~Exists(IssueAssignee.objects.filter(issue_id=OuterRef("pk"), deleted_at__isnull=True)))


def names_of(user_ids):
    return {user.id: person_name(user) for user in User.objects.filter(id__in=user_ids)}


def by_group(rows, key, group="state__group"):
    """{key: {state group: n}} from rows of (key, group, n)."""
    out = {}
    for row in rows:
        if row[group] in GROUPS:
            out.setdefault(row[key], dict.fromkeys(GROUPS, 0))[row[group]] = row["n"]
    return out


def group_counts(items):
    """{state group: how many of these work items are in it}, every group named."""
    out = dict.fromkeys(GROUPS, 0)
    for group, n in items.values_list("state__group").annotate(n=Count("id")).order_by():
        if group in out:
            out[group] = n
    return out


def assignee_groups(items, access):
    """{assignee: {state group: n}} of these work items."""
    rows = (
        assignments(items, access)
        .values("assignee_id", "issue__state__group")
        .annotate(n=Count("issue_id", distinct=True))
        .order_by()
    )
    return by_group(rows, "assignee_id", "issue__state__group")


def ranked(rows, limit):
    """Rows by their total, most first, then by label; (the first `limit`, how many more there are)."""
    rows = sorted(rows, key=lambda row: (-row["total"], row["label"].lower()))
    return rows[:limit], max(0, len(rows) - limit)


# ---- the options a kind takes, offered as choices -----------------------------------------------------
@dataclass(frozen=True)
class Option:
    key: str
    label: str
    choices: tuple  # ((id, words), ...)
    default: object
    hint: str = ""
    # More choices that depend on the workspace (its people, its roles, its fields): workspace -> ((id, words), ...).
    source: Callable = None
    # What the source adds, in words, for the refusal of a value that is none of the choices.
    others: str = ""

    def choices_of(self, workspace):
        return self.choices + tuple(self.source(workspace)) if self.source and workspace is not None else self.choices

    def clean(self, config, workspace=None, strict=True):
        value = config.get(self.key)
        if value is None:
            return self.default
        if self.source and not strict and isinstance(value, str):
            return value  # a saved choice that is gone (a person who left): the widget says so itself
        ids = [choice for choice, _ in self.choices_of(workspace)]
        # One of the choices as it is, of its own type: 10.0 equals 10 and True equals 1, but neither is a choice.
        if not any(type(value) is type(choice) and value == choice for choice in ids):
            if self.others:
                own = ", ".join(str(choice) for choice, _ in self.choices)
                raise invalid(self.key, f"{self.label}: choose one of {own}, or {self.others}.")
            if self.source:
                raise invalid(self.key, f"{self.label}: choose one of the choices offered.")
            raise invalid(self.key, f"{self.label}: choose one of {', '.join(str(i).lower() for i in ids)}.")
        return value

    def as_dict(self, workspace=None, fields=None):
        """With fields (the keys of the fields a dashboard's project carries), a choice that is a field is offered
        only when it is one of them."""
        choices = self.choices_of(workspace)
        if fields is not None:
            choices = [c for c in choices if widget_fields.key_of(c[0]) in (None, *fields)]
        return {
            "key": self.key,
            "label": self.label,
            "hint": self.hint,
            "default": self.default,
            "choices": [{"id": choice, "label": words} for choice, words in choices],
        }


def yes_no(key, label, hint=""):
    return Option(key, label, ((False, "No"), (True, "Yes")), False, hint)


@dataclass(frozen=True)
class Kind:
    key: str
    label: str
    description: str
    width: int
    height: int
    data: Callable
    options: tuple = field(default=())
    filters: bool = True  # whether it counts work items, with the filters every such kind takes
    figures: tuple = field(default=())  # Figure: what it shows, each with a label its readers may rename
    # What its options must hold together, beyond each one's own choices: a function of the settings that raises
    # invalid(...) with the reason. Asked when the settings are saved, not when a saved widget is read.
    check: Callable = None
    # Settings that are not one choice of a list, by their name in PARTS, each with a form of its own in the editor.
    parts: tuple = field(default=())

    def clean(self, workspace, config, strict=True):
        out = clean_filters(workspace, config, strict) if self.filters else {}
        for option in self.options:
            out[option.key] = option.clean(config, workspace, strict)
        for part in self.parts:
            out.update(PARTS[part](workspace, config, strict))
        if out.get("compare") and out.get("period") == "all":
            raise invalid("compare", "Compare with the period before: choose a period; All time has none before it.")
        if self.figures:
            out["labels"] = clean_labels(config, self.figures)
        if self.check and strict:
            self.check(out)
        return out


@dataclass(frozen=True)
class Figure:
    """A figure a widget shows (a table's column, a chart's line), its label, and when it is shown: only while
    the option `when` names (key, value) has that value."""

    id: str
    label: str
    when: tuple = ()

    def as_dict(self):
        return {
            "id": self.id,
            "label": self.label,
            "when": {"key": self.when[0], "value": self.when[1]} if self.when else None,
        }


MAX_LABEL = 40


def clean_labels(config, figures):
    """{figure id: its readers' name for it}: the labels given, each trimmed; an empty one keeps the usual name."""
    labels = config.get("labels") or {}
    if not isinstance(labels, dict):
        raise invalid("labels", "Labels: a JSON object, a label for each figure by its id.")
    ids = [f.id for f in figures]
    out = {}
    for key, text in labels.items():
        if key not in ids:
            raise invalid("labels", f'Labels: there is no figure "{key}". The figures are: {", ".join(ids)}.')
        if not isinstance(text, str) or len(text.strip()) > MAX_LABEL:
            raise invalid("labels", f"Labels: each is a text of up to {MAX_LABEL} characters.")
        if text.strip():
            out[key] = text.strip()
    return out


def labelled(config, figure_id, usual):
    return config.get("labels", {}).get(figure_id) or usual


MOST_TARGET = 1_000_000


def clean_target(workspace, config, strict=True):
    """How many a Number is out of ("19 of 80"), or None: a whole number, for a measure that is a count."""
    target = config.get("target")
    if target in (None, ""):
        return {"target": None}
    if isinstance(target, bool) or not isinstance(target, int) or not 1 <= target <= MOST_TARGET:
        if strict:
            raise invalid("target", f"Target: a whole number, 1 to {MOST_TARGET:,}, or none.")
        return {"target": None}
    if strict and config.get("measure") in TIMES:
        raise invalid("target", "Target: only for a number of work items, not for a time.")
    return {"target": target}


# The settings of a kind that are not one choice of a list (Kind.parts): (workspace, config, strict) -> settings.
PARTS = {"target": clean_target, "checklist": widget_checks.clean_checklist, "columns": widget_lists.clean_list}


# ---- Measures: what a figure is --------------------------------------------------------------------------
# items         how many work items, created in the period (what every counting widget counted before).
# completed     how many were completed in the period.
# average_time  of the work items completed in the period, the mean time each spent in progress.
# total_time    the time its work items spent in progress during the period, a stretch still open up to now.
# In progress is a state of the started group. Its stretches come from Plane's own record of state changes
# (IssueActivity, field "state"), so the work items of any project have them. Times are whole minutes.
MEASURES = {
    "items": "Work items",
    "completed": "Completed",
    "average_time": "Average time in progress",
    "total_time": "Total time in progress",
}
TIMES = ("average_time", "total_time")
MEASURE = Option(
    "measure",
    "Measure",
    tuple(MEASURES.items()),
    "items",
    "Work items: created in the period. Completed, and the average time in progress of those completed: completed "
    "in it. Total time in progress: spent in it.",
)
COMPARE = yes_no("compare", "Compare with the period before", "The same length of time just before the period.")
ALERT = yes_no("alert", "In red unless it is 0", "For what should not be there: something overdue or expired.")


def whole(minutes):
    return None if minutes is None else int(round(minutes))


def window(period, now):
    """(start, end) of the period: start None for all time."""
    return period_start(period, now), now


def window_before(period, now):
    """(start, end) of the same length of time just before the period, or None for all time."""
    start = period_start(period, now)
    return None if start is None else (period_start(period, start), start)


def within(items, at, start, end):
    items = items.filter(**{f"{at}__lt": end})
    return items.filter(**{f"{at}__gte": start}) if start else items


def completed_within(items, start, end):
    return within(items.filter(state__group="completed", completed_at__isnull=False), "completed_at", start, end)


def clock_stretches(items, now, clock):
    """{work item id: [(start, end)]}: from the date and time in the field clock[0] to the one in clock[1]. A work
    item with a start and no end yet runs up to now unless it is completed; one without a start has no time."""
    at = defaultdict(dict)
    for issue_id, key, moment in FieldValue.objects.filter(
        issue_id__in=items.values("id"), field__key__in=clock, value_datetime__isnull=False
    ).values_list("issue_id", "field__key", "value_datetime"):
        at[issue_id][key] = moment
    open_ones = set(items.exclude(state__group__in=("completed", "cancelled")).values_list("id", flat=True))
    out = {}
    for issue_id, found in at.items():
        start, end = found.get(clock[0]), found.get(clock[1])
        if end is None and issue_id in open_ones:
            end = now
        if start is not None and end is not None and end > start:
            out[issue_id] = [(start, end)]
    return out


def stretches(items, now, clock=None):
    """{work item id: [(start, end)]}: the stretches these work items spent in a state of the started group, from
    their creation and Plane's record of their state changes; one still open ends now. With a clock (the keys of
    two date and time fields, the dashboard's), the stretch from the one to the other instead."""
    if clock:
        return clock_stretches(items, now, clock)
    changes = defaultdict(list)
    rows = IssueActivity.objects.filter(issue_id__in=items.values("id"), field="state", deleted_at__isnull=True)
    for issue_id, old, new, at in rows.order_by("created_at").values_list(
        "issue_id", "old_identifier", "new_identifier", "created_at"
    ):
        changes[issue_id].append((old, new, at))
    first = list(items.values_list("id", "created_at", "state_id"))
    states = {old for found in changes.values() for old, _, _ in found[:1]} | {row[2] for row in first}
    states |= {new for found in changes.values() for _, new, _ in found}
    started = set(
        State.all_state_objects.filter(id__in=[s for s in states if s], group="started").values_list("id", flat=True)
    )
    out = {}
    for issue_id, created, current in first:
        found = changes.get(issue_id, [])
        state, since, spans = (found[0][0] if found else current), created, []
        for _old, new, at in found:
            if state in started:
                spans.append((since, at))
            state, since = new, at
        if state in started:
            spans.append((since, now))
        if spans:
            out[issue_id] = spans
    return out


def minutes_in(spans, start=None, end=None):
    """The minutes of these stretches between start and end (either None: no bound)."""
    total = 0.0
    for begun, ended in spans:
        begun, ended = max(begun, start) if start else begun, min(ended, end) if end else ended
        total += max(0.0, (ended - begun).total_seconds())
    return total / 60


def times_in(items, measures, windows, clock=None):
    """For each window (start, end), {time measure: {work item id: its minutes}}, from one reading of the stretches:
    the whole time of the work items completed in the window (average_time), the time spent in it (total_time)."""
    starts, end = [start for start, _ in windows], max(end for _, end in windows)
    start = None if None in starts else min(starts)
    done, at = Q(state__group="completed", completed_at__isnull=False, completed_at__lt=end), {}
    if start:
        done &= Q(completed_at__gte=start)
    if "average_time" in measures:
        at = dict(items.filter(done).values_list("id", "completed_at"))
    if "total_time" not in measures:
        items = items.filter(done)
    elif start and not clock:
        # Of their own workspace alone, not every state change on the server.
        moved = IssueActivity.objects.filter(
            workspace_id=OuterRef("workspace_id"), issue_id=OuterRef("pk"), field="state", created_at__gte=start
        )
        wanted = Q(state__group="started") | Q(Exists(moved))
        items = items.filter(wanted | done if "average_time" in measures else wanted)
    spans = stretches(items, end, clock)
    out = []
    for since, until in windows:
        values = {
            "average_time": {
                key: minutes_in(spans[key])
                for key, moment in at.items()
                if key in spans and moment < until and (since is None or moment >= since)
            },
            "total_time": {key: minutes_in(found, since, until) for key, found in spans.items()},
        }
        out.append({m: {key: value for key, value in values[m].items() if value > 0} for m in measures})
    return out


def per_item(items, measure, start, end, clock=None):
    """{work item id: its value}: 1 for each counted work item, minutes for a time; only those the measure counts."""
    if measure == "items":
        return dict.fromkeys(within(items, "created_at", start, end).values_list("id", flat=True), 1)
    if measure == "completed":
        return dict.fromkeys(completed_within(items, start, end).values_list("id", flat=True), 1)
    return times_in(items, (measure,), [(start, end)], clock)[0][measure]


def combined(values, measure):
    """The measure of a set of work items, from their values: a count, a total, or a mean (None without any)."""
    values = list(values)
    if measure == "average_time":
        return whole(sum(values) / len(values)) if values else None
    return whole(sum(values)) if measure == "total_time" else len(values)


def measured(items, measure, start, end, clock=None):
    if measure == "items":
        return within(items, "created_at", start, end).count()
    if measure == "completed":
        return completed_within(items, start, end).count()
    return combined(per_item(items, measure, start, end, clock).values(), measure)


def measured_each(items, measure, windows, clock=None):
    """measured() for each window (start, end); a time measure reads the work items once for all of them."""
    if measure not in TIMES:
        return [measured(items, measure, start, end, clock) for start, end in windows]
    return [combined(found[measure].values(), measure) for found in times_in(items, (measure,), windows, clock)]


def by_assignee(items, values, access):
    """{assignee: [the values of their work items]}, from per_item's values."""
    out = defaultdict(list)
    for issue_id, assignee_id in assignments(items, access).values_list("issue_id", "assignee_id"):
        if issue_id in values:
            out[assignee_id].append(values[issue_id])
    return out


# ---- Number -------------------------------------------------------------------------------------------
def count_data(access, config):
    """The measure over the period; with compare, also over the same length of time just before it."""
    items, extra = scoped(access, {**config, "period": "all"})
    now, measure = timezone.now(), config["measure"]
    earlier = window_before(config["period"], now) if config["compare"] else None
    windows = [window(config["period"], now), *([earlier] if earlier else [])]
    values = measured_each(items, measure, windows, config.get("clock"))
    out = {"measure": measure, "value": values[0], "before": values[1] if earlier else None}
    return {**out, "compared": earlier is not None, "target": config["target"], "alert": config["alert"], **extra}


# ---- Bar chart: work items counted by state, priority, assignee or project -----------------------------
A_FIELD = "a field of the workspace (field:<its key>)"
GONE_FIELD = "The field this widget counts by is no longer in the workspace: choose another."


def field_bars(access, items, by, limit):
    """(the bars of a field's values, the most work items first up to limit, then one for those with no value; how
    many more values there are; the field's label; notes). A field that has gone leaves no bars and a note."""
    field = widget_fields.by_field(access.workspace, by)
    if field is None:
        return [], 0, None, [GONE_FIELD]
    bars, more = ranked(widget_fields.groups(items, field, GROUPS), limit)
    left = group_counts(widget_fields.without(items, field))
    if sum(left.values()):
        bars.append({"id": None, "label": widget_fields.NO_VALUE, "total": sum(left.values()), "counts": left})
    return bars, more, field.label, []


BAR_BY = Option(
    "by",
    "Count by",
    (
        ("state_group", "State"),
        ("priority", "Priority"),
        ("assignee", "Assignee"),
        ("project", "Project"),
        ("label", "Label"),
        ("age", "How long in progress"),
    ),
    "state_group",
    "How long in progress: the work items in progress now, by how long ago work on them started.",
    source=widget_fields.by_choices,
    others=A_FIELD,
)
# (id, label, days under which a work item is in the bar): how long ago work on it started.
AGES = (
    ("day", "Under a day", 1),
    ("days", "1 to 3 days", 3),
    ("week", "3 to 7 days", 7),
    ("weeks", "1 to 2 weeks", 14),
    ("month", "2 to 4 weeks", 28),
    ("longer", "Over 4 weeks", None),
)


AGE_ITEMS = 100


def age_bars(items, clock):
    """A bar an age: the work items in progress now (in a state of the started group), by how long ago work on them
    first started: their first stretch in progress, or the dashboard's start field."""
    now = timezone.now()
    started = stretches(items.filter(state__group="started"), now, clock)
    found = {key: [] for key, _, _ in AGES}
    for issue_id, spans in started.items():
        days = (now - spans[0][0]).total_seconds() / 86400
        found[next(key for key, _, under in AGES if under is None or days < under)].append((spans[0][0], issue_id))
    # Each bar's work items, the longest in progress first, for the page to list: up to AGE_ITEMS of a bar.
    shown = {key: sorted(rows)[:AGE_ITEMS] for key, rows in found.items()}
    ids = [issue_id for rows in shown.values() for _, issue_id in rows]
    rows = {row.id: row for row in items.filter(id__in=ids).select_related("project", "state")}
    people = defaultdict(list)
    for row in IssueAssignee.objects.filter(issue_id__in=ids, deleted_at__isnull=True).select_related("assignee"):
        people[row.issue_id].append(person_name(row.assignee))
    bars = [
        {
            "id": key,
            "label": label,
            "total": len(found[key]),
            "items": [
                {
                    "id": issue_id,
                    "key": f"{rows[issue_id].project.identifier}-{rows[issue_id].sequence_id}",
                    "name": rows[issue_id].name,
                    "state": rows[issue_id].state.name if rows[issue_id].state else None,
                    "state_group": rows[issue_id].state.group if rows[issue_id].state else None,
                    "assignees": sorted(people[issue_id], key=str.lower),
                    "since": since,
                }
                for since, issue_id in shown[key]
                if issue_id in rows
            ],
        }
        for key, label, _ in AGES
    ]
    return bars, sum(bar["total"] for bar in bars)


BAR_STACK = yes_no("stack", "Split each bar by state", "For bars by assignee, project, label or a field.")
NO_LABEL = "No label"
BAR_LIMIT = Option("limit", "Bars at most", ((5, "5"), (10, "10"), (15, "15"), (20, "20")), 10)
TWICE = "A work item with two assignees counts for both."


def label_bars(items, limit):
    """(a bar for each label of these work items by its name, the most work items first up to limit, then one for
    those with none; how many more labels there are). Two projects' labels of the same name are one bar."""
    rows = IssueLabel.objects.filter(
        issue_id__in=items.values("id"), deleted_at__isnull=True, label__deleted_at__isnull=True
    )
    counts = by_group(
        rows.annotate(name=F("label__name"))
        .values("name", "issue__state__group")
        .annotate(n=Count("issue_id", distinct=True))
        .order_by(),
        "name",
        "issue__state__group",
    )
    bars = [{"id": name, "label": name, "total": sum(c.values()), "counts": c} for name, c in counts.items()]
    bars, more = ranked(bars, limit)
    left = group_counts(unlabelled(items))
    if sum(left.values()):
        bars.append({"id": None, "label": NO_LABEL, "total": sum(left.values()), "counts": left})
    return bars, more


def labelled_with(items, name):
    rows = IssueLabel.objects.filter(label__name=name, deleted_at__isnull=True, label__deleted_at__isnull=True)
    return items.filter(id__in=rows.values("issue_id"))


def unlabelled(items):
    rows = IssueLabel.objects.filter(issue_id=OuterRef("pk"), deleted_at__isnull=True, label__deleted_at__isnull=True)
    return items.filter(~Exists(rows))


def bar_data(access, config):
    items, extra = scoped(access, config)
    by, limit = config["by"], config["limit"]
    of_field = widget_fields.key_of(by) is not None
    stack = config["stack"] and (by in ("assignee", "project", "label") or of_field)
    more, notes, by_label = 0, [], None
    if by == "age":
        bars, total = age_bars(items, config.get("clock"))
        return {"by": by, "stack": False, "groups": [], "bars": bars, "more": 0, "total": total, "notes": [], **extra}
    if by == "state_group":
        counts = group_counts(items)
        bars = [{"id": g, "label": GROUP_WORDS[g], "total": counts[g]} for g in GROUPS]
    elif by == "priority":
        counts = dict(items.values_list("priority").annotate(n=Count("id")).order_by())
        bars = [{"id": p, "label": PRIORITY_WORDS[p], "total": counts.get(p, 0)} for p in PRIORITIES]
    elif by == "project":
        rows = by_group(items.values("project_id", "state__group").annotate(n=Count("id")).order_by(), "project_id")
        names = dict(Project.objects.filter(id__in=rows).values_list("id", "name"))
        bars = [
            {"id": key, "label": names.get(key, "A project"), "total": sum(c.values()), "counts": c}
            for key, c in rows.items()
        ]
        bars, more = ranked(bars, limit)
    elif by == "label":
        bars, more = label_bars(items, limit)
    elif of_field:
        bars, more, by_label, notes = field_bars(access, items, by, limit)
    else:
        rows = assignee_groups(items, access)
        names = names_of(rows)
        bars = [
            {"id": key, "label": names.get(key, "Former member"), "total": sum(c.values()), "counts": c}
            for key, c in rows.items()
        ]
        bars, more = ranked(bars, limit)
        nobody = group_counts(unassigned(items))
        if sum(nobody.values()):
            bars.append({"id": None, "label": "Unassigned", "total": sum(nobody.values()), "counts": nobody})
        notes.append(TWICE)
    for bar in bars:
        counts = bar.pop("counts", None)
        if stack:
            bar["counts"] = counts
    return {
        "by": by,
        "by_label": by_label,
        "stack": stack,
        "groups": [{"id": g, "label": labelled(config, g, GROUP_WORDS[g])} for g in GROUPS] if stack else [],
        "bars": bars,
        "more": more,
        "total": items.count(),
        "notes": notes,
        **extra,
    }


# ---- Horizontal bars: by state, or the open ones by assignee -------------------------------------------
ROWS_SHOW = Option(
    "show",
    "Show",
    (("state", "Work items by state"), ("open_assignee", "Open work items by assignee")),
    "state",
    source=widget_fields.rows_choices,
    others=A_FIELD,
)
ROWS_LIMIT = Option(
    "limit", "Bars at most", ((5, "5"), (10, "10"), (15, "15"), (20, "20")), 10, "For bars by assignee or by a field."
)


def open_only(items):
    """Those not completed or cancelled."""
    return items.filter(state__group__in=OPEN_GROUPS)


def rows_data(access, config):
    """Bars drawn sideways, the longest name readable: a bar for each state by its name, in the order of the
    workflow (states of the same name in two projects are one bar), a bar for each assignee of the work items
    that are open, most first, or a bar for each value of a field."""
    items, extra = scoped(access, config)
    show, more, notes, by_label = config["show"], 0, [], None
    if show == "state":
        counted = items.values_list("state__name", "state__group").annotate(n=Count("id")).order_by()
        bars = [
            {"id": name, "label": name, "total": n, "group": group} for name, group, n in counted if group in GROUPS
        ]
        bars.sort(key=lambda bar: (GROUPS.index(bar["group"]), -bar["total"], bar["label"].lower()))
    elif widget_fields.key_of(show):
        bars, more, by_label, notes = field_bars(access, items, show, config["limit"])
        bars = [{"id": bar["id"], "label": bar["label"], "total": bar["total"]} for bar in bars]
    else:
        items = open_only(items)
        rows = assignee_groups(items, access)
        names = names_of(rows)
        bars = [
            {"id": key, "label": names.get(key, "Former member"), "total": sum(c.values())} for key, c in rows.items()
        ]
        bars, more = ranked(bars, config["limit"])
        nobody = unassigned(items).count()
        if nobody:
            bars.append({"id": None, "label": "Unassigned", "total": nobody})
        notes.append(TWICE)
    return {
        "show": show,
        "by_label": by_label,
        "bars": bars,
        "more": more,
        "total": items.count(),
        "notes": notes,
        **extra,
    }


# ---- Line chart: per day, week or month over the period --------------------------------------------------
LINE_SERIES = Option(
    "series",
    "Lines",
    (
        ("flow", "Created and completed"),
        ("completed_by_project", "Completed, one line per project"),
        ("average_time", "Average time in progress, of those completed"),
        ("total_time", "Total time in progress"),
    ),
    "flow",
)
MAX_LINES = 6  # beyond it, the projects with the fewest completed are one line, "Other projects"
TRUNC = {"day": TruncDate, "week": TruncWeek, "month": TruncMonth}


def floor(day, unit):
    if unit == "week":
        return day - datetime.timedelta(days=day.weekday())
    if unit == "month":
        return day.replace(day=1)
    return day


def step(day, unit):
    if unit == "week":
        return day + datetime.timedelta(days=7)
    if unit == "month":
        return day + relativedelta(months=1)
    return day + datetime.timedelta(days=1)


def buckets(access, items, period):
    """The time buckets: from the start of the period (or the first work item, for all time), at least
    a week, to today where the workspace is; per day up to 45 days, per week (from Monday) up to 30 weeks, per
    month beyond. (unit, the first day of each bucket, its time zone)."""
    zone = ZoneInfo(access.workspace.timezone or "UTC")
    today = timezone.now().astimezone(zone).date()
    start = period_start(period)
    if start is None:
        first = items.aggregate(first=Min("created_at"))["first"]
        start = first or timezone.now()
    first = min(start.astimezone(zone).date(), today - datetime.timedelta(days=6))
    span = (today - first).days + 1
    unit = "day" if span <= 45 else "week" if span <= 210 else "month"
    days, day = [], floor(first, unit)
    while day <= today:
        days.append(day)
        day = step(day, unit)
    return unit, days, zone


def per_bucket(rows, days, key=None):
    """{key: [n per bucket]} (or the one list, without a key) from rows of (b, [key,] n)."""
    at = {day: k for k, day in enumerate(days)}
    out = {}
    for row in rows:
        b = row["b"].date() if isinstance(row["b"], datetime.datetime) else row["b"]
        k = at.get(b)
        if k is not None:
            out.setdefault(row[key] if key else None, [0] * len(days))[k] += row["n"]
    return out if key else out.get(None, [0] * len(days))


def time_line(access, config):
    """One line: the time measure per bucket of the period (each bucket from its first day to the next's)."""
    items, extra = scoped(access, {**config, "period": "all"})
    unit, days, zone = buckets(access, items, config["period"])
    now, measure = timezone.now(), config["series"]
    starts = [datetime.datetime.combine(day, datetime.time.min, tzinfo=zone) for day in days]
    windows = [(start, min(now, starts[k + 1]) if k + 1 < len(starts) else now) for k, start in enumerate(starts)]
    values = measured_each(items, measure, windows, config.get("clock"))
    line = {"id": measure, "label": labelled(config, measure, MEASURES[measure]), "values": values}
    return {
        "unit": unit,
        "points": [day.isoformat() for day in days],
        "series": [line],
        "more": 0,
        "minutes": True,
        **extra,
    }


def line_data(access, config):
    if config["series"] in TIMES:
        return time_line(access, config)
    items, extra = scoped(access, config)
    unit, days, zone = buckets(access, items, config["period"])
    trunc = TRUNC[unit]
    completed = items.filter(state__group="completed", completed_at__isnull=False).annotate(
        b=trunc("completed_at", tzinfo=zone)
    )
    more = 0
    if config["series"] == "flow":
        created = items.annotate(b=trunc("created_at", tzinfo=zone)).values("b").annotate(n=Count("id")).order_by()
        series = [
            {"id": "created", "label": labelled(config, "created", "Created"), "values": per_bucket(created, days)},
            {
                "id": "completed",
                "label": labelled(config, "completed", "Completed"),
                "values": per_bucket(completed.values("b").annotate(n=Count("id")).order_by(), days),
            },
        ]
    else:
        lines = per_bucket(completed.values("b", "project_id").annotate(n=Count("id")).order_by(), days, "project_id")
        names = dict(
            projects_in_scope(access, config).filter(id__in=items.values("project_id")).values_list("id", "name")
        )
        rows = [{"id": key, "label": name, "values": lines.get(key, [0] * len(days))} for key, name in names.items()]
        rows.sort(key=lambda row: (-sum(row["values"]), row["label"].lower()))
        if len(rows) > MAX_LINES:
            kept, rest = rows[: MAX_LINES - 1], rows[MAX_LINES - 1 :]
            other = [sum(values) for values in zip(*(row["values"] for row in rest))]
            rows, more = [*kept, {"id": "other", "label": "Other projects", "values": other}], len(rest)
        series = rows
    return {
        "unit": unit,
        "points": [day.isoformat() for day in days],
        "series": series,
        "more": more,
        "minutes": False,
        **extra,
    }


# ---- Table: by project or by assignee, with the work items in each state and the overdue ones -----------
TABLE_ROWS = Option(
    "rows",
    "A row per",
    (("project", "Project"), ("assignee", "Assignee")),
    "project",
    source=widget_fields.by_choices,
    others=A_FIELD,
)
COLUMNS = (
    ("total", "Total"),
    ("pending", "Pending"),
    ("started", "In progress"),
    ("completed", "Completed"),
    ("cancelled", "Cancelled"),
    ("overdue", "Overdue"),
)
TIME_COLUMNS = (
    ("completed", "Completed"),
    ("average_time", "Average time in progress"),
    ("total_time", "Total time in progress"),
)
TABLE_COLUMNS = Option(
    "columns",
    "Columns",
    (("states", "Work items by state"), ("measures", "Completed and time in progress")),
    "states",
    "By state: its work items created in the period, by their state now. Completed and time in progress: as the "
    "measures count them.",
)
MAX_ROWS = 50


def table_words(access, config):
    """What a table's rows are, when they are the values of a field: its label."""
    field = widget_fields.by_field(access.workspace, config["rows"])
    return {"rows_label": field.label if field is not None else None}


def table_notes(access, config):
    if config["rows"] == "assignee":
        return [TWICE]
    gone = widget_fields.key_of(config["rows"]) and widget_fields.by_field(access.workspace, config["rows"]) is None
    return [GONE_FIELD] if gone else []


def field_rows(access, items, late, by):
    """A table's rows when they are a field's values: (a row a value, the row of the work items with none)."""
    field = widget_fields.by_field(access.workspace, by)
    if field is None:
        return [], []
    overdue = {g["id"]: g["total"] for g in widget_fields.groups(late, field, GROUPS)}
    rows = [
        {"id": g["id"], "label": g["label"], **table_values(g["counts"], overdue.get(g["id"], 0))}
        for g in widget_fields.groups(items, field, GROUPS)
    ]
    left = group_counts(widget_fields.without(items, field))
    if not sum(left.values()):
        return rows, []
    none = table_values(left, widget_fields.without(late, field).count())
    return rows, [{"id": None, "label": widget_fields.NO_VALUE, **none}]


def table_values(groups, overdue):
    groups = groups or dict.fromkeys(GROUPS, 0)
    return {
        "total": sum(groups.values()),
        "pending": groups["backlog"] + groups["unstarted"],
        "started": groups["started"],
        "completed": groups["completed"],
        "cancelled": groups["cancelled"],
        "overdue": overdue,
    }


def measure_rows(access, config):
    """The table with a column per measure (TIME_COLUMNS): each row's work items completed in the period, their
    average time in progress, and the time its work items spent in progress during the period."""
    items, extra = scoped(access, {**config, "period": "all"})
    start, end = window(config["period"], timezone.now())
    [times] = times_in(items, TIMES, [(start, end)], config.get("clock"))
    values = {key: times[key] if key in TIMES else per_item(items, key, start, end) for key, _ in TIME_COLUMNS}

    def row(chosen):
        return {key: combined([values[key][i] for i in chosen if i in values[key]], key) for key, _ in TIME_COLUMNS}

    if config["rows"] == "project":
        mine = defaultdict(set)
        counted = set().union(*values.values())
        for issue_id, project_id in items.filter(id__in=counted).values_list("id", "project_id"):
            mine[project_id].add(issue_id)
        rows = [
            {"id": p.id, "label": p.name, "identifier": p.identifier, **row(mine.get(p.id, set()))}
            for p in projects_in_scope(access, config)
        ]
        tail = []
    elif widget_fields.key_of(config["rows"]):
        field, counted = widget_fields.by_field(access.workspace, config["rows"]), set().union(*values.values())
        found = widget_fields.members(items.filter(id__in=counted), field) if field is not None else []
        rows = [{"id": key, "label": label, **row(ids)} for key, label, ids in found]
        alone = counted - set().union(*(ids for _, _, ids in found))
        tail = [{"id": None, "label": widget_fields.NO_VALUE, **row(alone)}] if alone and field is not None else []
    else:
        mine = defaultdict(set)
        for issue_id, assignee_id in assignments(items, access).values_list("issue_id", "assignee_id"):
            if any(issue_id in v for v in values.values()):
                mine[assignee_id].add(issue_id)
        names = names_of(mine)
        rows = [{"id": key, "label": names.get(key, "Former member"), **row(found)} for key, found in mine.items()]
        alone = set().union(*values.values()) - set(assignments(items, access).values_list("issue_id", flat=True))
        tail = [{"id": None, "label": "Unassigned", **row(alone)}] if alone else []
    rows = sorted(rows, key=lambda r: (-(r["completed"] or 0), -(r["total_time"] or 0), r["label"].lower()))
    rows, more = rows[:MAX_ROWS], max(0, len(rows) - MAX_ROWS)
    rows += tail
    every = set().union(*values.values())
    return {
        "rows_by": config["rows"],
        "columns": [{"id": key, "label": labelled(config, key, label)} for key, label in TIME_COLUMNS],
        "rows": rows,
        "totals": row(every) if len(rows) > 1 else None,
        "more": more,
        "notes": table_notes(access, config),
        **table_words(access, config),
        **extra,
    }


def table_data(access, config):
    if config["columns"] == "measures":
        return measure_rows(access, config)
    items, extra = scoped(access, config)
    late = items.filter(target_date__lt=workspace_today(access.workspace), state__group__in=OPEN_GROUPS)
    if config["rows"] == "project":
        groups = by_group(items.values("project_id", "state__group").annotate(n=Count("id")).order_by(), "project_id")
        overdue = dict(late.values_list("project_id").annotate(n=Count("id")).order_by())
        rows = [
            {
                "id": p.id,
                "label": p.name,
                "identifier": p.identifier,
                **table_values(groups.get(p.id), overdue.get(p.id, 0)),
            }
            for p in projects_in_scope(access, config)
        ]
        tail = []
    elif widget_fields.key_of(config["rows"]):
        rows, tail = field_rows(access, items, late, config["rows"])
    else:
        groups = assignee_groups(items, access)
        overdue = dict(
            assignments(late, access).values_list("assignee_id").annotate(n=Count("issue_id", distinct=True)).order_by()
        )
        names = names_of(groups)
        rows = [
            {"id": key, "label": names.get(key, "Former member"), **table_values(g, overdue.get(key, 0))}
            for key, g in groups.items()
        ]
        left = group_counts(unassigned(items))
        tail = [{"id": None, "label": "Unassigned", **table_values(left, unassigned(late).count())}]
        tail = tail if sum(left.values()) else []
    rows, more = ranked(rows, MAX_ROWS)
    rows += tail
    totals = None
    if len(rows) > 1:
        totals = table_values(group_counts(items), late.count())
    return {
        "rows_by": config["rows"],
        "columns": [{"id": key, "label": labelled(config, key, label)} for key, label in COLUMNS],
        "rows": rows,
        "totals": totals,
        "more": more,
        "notes": table_notes(access, config),
        **table_words(access, config),
        **extra,
    }


# ---- Work item list: the work items behind the figures ---------------------------------------------------
LIST_SORT = Option(
    "sort",
    "Order",
    (
        ("due", "Due date, soonest first"),
        ("priority", "Priority, most urgent first"),
        ("updated", "Last updated first"),
        ("created", "Newest first"),
        ("name", "Name, A to Z"),
        ("waiting", "Longest in its state first"),
    ),
    "due",
    source=widget_lists.date_choices,
    others="a date field of the workspace (field:<its key>)",
)
LIST_SIZE = Option("limit", "Work items at most", ((5, "5"), (10, "10"), (20, "20"), (50, "50"), (100, "100")), 10)
URGENCY = Case(
    *(When(priority=p, then=Value(n)) for n, p in enumerate(PRIORITIES)), default=Value(9), output_field=IntegerField()
)
ORDERS = {
    "due": (F("target_date").asc(nulls_last=True), URGENCY, "sequence_id"),
    "priority": (URGENCY, F("target_date").asc(nulls_last=True), "sequence_id"),
    "updated": ("-updated_at",),
    "created": ("-created_at",),
    "name": (Lower("name"), "sequence_id"),
}


def list_data(access, config):
    items, extra = scoped(access, config)
    today = workspace_today(access.workspace)
    found, sort = items.select_related("project", "state"), config["sort"]
    in_order = None if sort in ORDERS else widget_lists.ordered(access.workspace, found, sort)
    if in_order is None:
        in_order = found.order_by(*ORDERS.get(sort, ORDERS["due"]))
    rows = list(in_order[: config["limit"]])
    people = widget_lists.names_of(
        IssueAssignee.objects.filter(issue_id__in=[r.id for r in rows], deleted_at__isnull=True).select_related(
            "assignee"
        )
    )
    columns, said = widget_lists.table(access, items, rows, config, people) if config["columns"] else ([], {})
    return {
        "columns": columns,
        "items": [
            {
                "id": row.id,
                "key": f"{row.project.identifier}-{row.sequence_id}",
                "name": row.name,
                "project": {"id": row.project_id, "identifier": row.project.identifier},
                "state": {"name": row.state.name, "group": row.state.group} if row.state else None,
                "priority": row.priority,
                "assignees": people.get(row.id, []),
                "target_date": row.target_date,
                "overdue": bool(
                    row.target_date and row.target_date < today and row.state and row.state.group in OPEN_GROUPS
                ),
                "values": said.get(row.id, {}),
            }
            for row in rows
        ],
        "total": items.count(),
        **extra,
    }


# ---- Checklist: several choice fields side by side ---------------------------------------------------------
def checklist_data(access, config):
    items, extra = scoped(access, config)
    return {**widget_checks.checklist(access.workspace, items, config), **extra}


# ---- Leaderboard: the people with the most, or fewest, work items ---------------------------------------
LEADER_ORDER = Option("order", "Show", (("most", "The most first"), ("least", "The fewest first")), "most")
LEADER_SIZE = Option("limit", "People", ((3, "3"), (5, "5"), (10, "10")), 3)


def leaderboard_data(access, config):
    """The members (not guests) of the projects it counts who have a work item of those projects assigned to them,
    whatever its state or age, each with the measure of the work items assigned to them. A member who is never
    assigned work there (an admin, say) is not ranked; one who is, with none that the widget counts, counts 0, so
    the fewest first shows who has the least on their plate. For the average time, someone with no work item
    completed has no figure and is left out."""
    items, extra = scoped(access, {**config, "period": "all"})
    measure = config["measure"]
    theirs = counted_work_items(access).filter(project_id__in=projects_in_scope(access, config).values("id"))
    people = (
        ProjectMember.objects.filter(
            project_id__in=projects_in_scope(access, config).values("id"),
            is_active=True,
            role__gte=ROLE.MEMBER.value,
            member__is_bot=False,
            member_id__in=assignments(theirs, access).values("assignee_id"),
        )
        .values_list("member_id", flat=True)
        .distinct()
    )
    values = by_assignee(
        items, per_item(items, measure, *window(config["period"], timezone.now()), config.get("clock")), access
    )
    names = names_of(set(people))
    rows = [{"id": key, "name": name, "value": combined(values.get(key, []), measure)} for key, name in names.items()]
    rows = [row for row in rows if row["value"] is not None]
    sign = -1 if config["order"] == "most" else 1
    rows.sort(key=lambda row: (sign * row["value"], row["name"].lower()))
    return {
        "order": config["order"],
        "measure": measure,
        "people": rows[: config["limit"]],
        "population": len(rows),
        **extra,
    }


# ---- Me and the team: the viewer's average time in progress beside everyone's ------------------------------
TEAM_DAYS = (7, 30, 60)


def team_data(access, config):
    """For each of the last 7, 30 and 60 days: the mean time in progress of the work items completed in it that
    are assigned to the viewer, and of all those completed in it (the team's, the viewer's among them), with how
    many each is a mean of. A mean of none is None. Lower is faster. The team's is for those who are shown
    everyone's figures (ADR 0043): anyone else has their own, and none for the team."""
    items = counted_work_items(access)
    hidden = 0
    if config.get("projects"):
        mine = {str(i) for i in visible_projects(access.user, access.workspace).values_list("id", flat=True)}
        hidden = sum(1 for project in config["projects"] if project not in mine)
        items = items.filter(project_id__in=config["projects"])
    now = timezone.now()
    # One reading of the longest stretch of time serves the shorter ones: each work item's minutes and its day.
    longest = now - datetime.timedelta(days=max(TEAM_DAYS))
    done = completed_within(items, longest, now)
    minutes = {key: minutes_in(found) for key, found in stretches(done, now, config.get("clock")).items()}
    minutes = {key: value for key, value in minutes.items() if value > 0}
    at = dict(done.filter(id__in=minutes).values_list("id", "completed_at"))
    own = set(assignments(done, access).filter(assignee=access.user).values_list("issue_id", flat=True))
    rows = []
    for days in TEAM_DAYS:
        start = now - datetime.timedelta(days=days)
        team = [value for key, value in minutes.items() if at[key] >= start] if access.counts_everyone else []
        me = [value for key, value in minutes.items() if at[key] >= start and key in own]
        rows.append(
            {
                "days": days,
                "label": f"Last {days} days",
                "mine": combined(me, "average_time"),
                "mine_count": len(me),
                "team": combined(team, "average_time"),
                "team_count": len(team),
            }
        )
    no_projects = not memberships(access.user, access.workspace).exists()
    return {"rows": rows, "hidden_projects": hidden, "note": NO_PROJECTS if no_projects else None}


# ---- Each person and the team: a row a person, against the team and against themselves ------------------------
PEOPLE_DAYS = (7, 30, 90)
PEOPLE_SIZE = Option("limit", "People at most", ((5, "5"), (10, "10"), (20, "20"), (50, "50")), 10)


def people_data(access, config):
    """A row for each member (not a guest) of the projects it counts who has a figure, by name. For each of the
    last 7, 30 and 90 days: the mean time in progress of the work items completed in it that are assigned to them
    (mine, of count), the same for the stretch of the same length just before it (before), and the team's mean
    for the period, everyone's work items among it. A mean of none is None. Lower is faster. Someone who is shown
    their own figures only (ADR 0043) has their own row, and no mean for the team."""
    items = counted_work_items(access)
    hidden = 0
    if config.get("projects"):
        seen = {str(i) for i in visible_projects(access.user, access.workspace).values_list("id", flat=True)}
        hidden = sum(1 for project in config["projects"] if project not in seen)
        items = items.filter(project_id__in=config["projects"])
    now = timezone.now()
    # One reading, back to the start of the longest stretch before: each work item's minutes and when it ended.
    done = completed_within(items, now - datetime.timedelta(days=2 * max(PEOPLE_DAYS)), now)
    minutes = {key: minutes_in(found) for key, found in stretches(done, now, config.get("clock")).items()}
    minutes = {key: value for key, value in minutes.items() if value > 0}
    at = dict(done.filter(id__in=minutes).values_list("id", "completed_at"))
    theirs = defaultdict(set)
    for issue_id, assignee_id in assignments(done, access).values_list("issue_id", "assignee_id"):
        theirs[assignee_id].add(issue_id)

    def mean(start, end, only=None):
        found = [m for key, m in minutes.items() if start <= at[key] < end and (only is None or key in only)]
        return combined(found, "average_time"), len(found)

    spans = [
        (days, now - datetime.timedelta(days=days), now - datetime.timedelta(days=2 * days)) for days in PEOPLE_DAYS
    ]
    periods = [
        {"days": days, "label": f"Last {days} days", "team": mean(start, now)[0] if access.counts_everyone else None}
        for days, start, _ in spans
    ]
    members = (
        ProjectMember.objects.filter(
            project_id__in=projects_in_scope(access, config).values("id"),
            is_active=True,
            role__gte=ROLE.MEMBER.value,
            member__is_bot=False,
        )
        .values_list("member_id", flat=True)
        .distinct()
    )
    rows = []
    for key, name in names_of(set(members)).items():
        cells = []
        for days, start, earlier in spans:
            mine, count = mean(start, now, theirs[key])
            cells.append({"days": days, "mine": mine, "count": count, "before": mean(earlier, start, theirs[key])[0]})
        if any(cell["mine"] is not None or cell["before"] is not None for cell in cells):
            rows.append({"id": key, "name": name, "periods": cells})
    rows.sort(key=lambda row: row["name"].lower())
    limit = config["limit"]
    no_projects = not memberships(access.user, access.workspace).exists()
    return {
        "periods": periods,
        "people": rows[:limit],
        "more": max(0, len(rows) - limit),
        "hidden_projects": hidden,
        "note": NO_PROJECTS if no_projects else None,
    }


# ---- Modules by assignee: how far each module is, and each person's share of it --------------------------------
MODULE_SIZE = Option("limit", "Modules at most", ((5, "5"), (10, "10"), (20, "20"), (50, "50")), 20)
MODULE_NOTES = ["Cancelled work items are not counted.", TWICE]


def share(completed, total):
    """{total, completed, percent}: the whole percent completed; None with nothing to complete."""
    return {"total": total, "completed": completed, "percent": round(100 * completed / total) if total else None}


def modules_data(access, config):
    """A row for each module (not archived) of the projects it counts, by name: its work items that are not
    cancelled, how many of them are completed, and the same for each person they are assigned to (the most work
    items first; those assigned to nobody last). A module's own figures count each work item once."""
    items, extra = scoped(access, {**config, "period": "all"})
    modules = Module.objects.filter(project_id__in=projects_in_scope(access, config).values("id"))
    modules = modules.filter(archived_at__isnull=True).order_by("name", "created_at")
    limit = config["limit"]
    shown = list(modules[:limit])
    inside = ModuleIssue.objects.filter(
        module__in=shown, issue_id__in=items.exclude(state__group="cancelled").values("id")
    ).order_by()
    counts = {
        "total": Count("issue_id", distinct=True),
        "completed": Count("issue_id", distinct=True, filter=Q(issue__state__group="completed")),
    }
    own = {row["module_id"]: row for row in inside.values("module_id").annotate(**counts)}
    # The live assignee rows, the viewer's own alone where they are shown their own figures only (assignments()).
    live = Q(issue__issue_assignee__deleted_at__isnull=True)
    if not access.counts_everyone:
        live &= Q(issue__issue_assignee__assignee=access.user)
    theirs = defaultdict(list)
    for row in (
        inside.annotate(assigned=FilteredRelation("issue__issue_assignee", condition=live))
        .values("module_id", person=F("assigned__assignee_id"))
        .annotate(**counts)
    ):
        theirs[row["module_id"]].append(row)
    names = names_of({row["person"] for rows in theirs.values() for row in rows if row["person"]})

    def figures(row):
        return share(row["completed"], row["total"])

    rows = []
    for module in shown:
        people = [
            {"id": row["person"], "name": names.get(row["person"], "Former member"), **figures(row)}
            for row in theirs[module.id]
            if row["person"] is not None
        ]
        people.sort(key=lambda row: (-row["total"], row["name"].lower()))
        for row in theirs[module.id]:
            if row["person"] is None:
                people.append({"id": None, "name": "Unassigned", **figures(row)})
        found = own.get(module.id, {"completed": 0, "total": 0})
        rows.append({"id": module.id, "name": module.name, **figures(found), "people": people})
    return {"modules": rows, "more": max(0, modules.count() - limit), "notes": MODULE_NOTES, **extra}


KINDS = {}


def register(kind):
    """Add a widget kind; a module that turns on adds its own."""
    KINDS[kind.key] = kind
    return kind


for _kind in (
    Kind(
        key="count",
        label="Number",
        description="One figure of the work items that match its filters, for whoever is looking: how many, how "
        "many were completed, or their time in progress; against the period before if you like.",
        width=3,
        height=1,
        data=count_data,
        options=(MEASURE, COMPARE, ALERT),
        parts=("target",),
    ),
    Kind(
        key="bar",
        label="Bar chart",
        description="Its work items counted by state, priority, assignee, project, label or one of the company's "
        "fields, a bar each.",
        width=6,
        height=2,
        data=bar_data,
        options=(BAR_BY, BAR_STACK, BAR_LIMIT),
        figures=tuple(Figure(group, GROUP_WORDS[group], ("stack", True)) for group in GROUPS),
    ),
    Kind(
        key="bar_rows",
        label="Horizontal bar chart",
        description="Its work items by state, the open ones by assignee, or its work items by one of the "
        "company's fields, a bar each, drawn sideways.",
        width=6,
        height=2,
        data=rows_data,
        options=(ROWS_SHOW, ROWS_LIMIT),
    ),
    Kind(
        key="line",
        label="Line chart",
        description="Its work items created and completed, or their time in progress, per day, week or month over "
        "its period.",
        width=6,
        height=2,
        data=line_data,
        options=(LINE_SERIES,),
        figures=(
            Figure("created", "Created", ("series", "flow")),
            Figure("completed", "Completed", ("series", "flow")),
            Figure("average_time", MEASURES["average_time"], ("series", "average_time")),
            Figure("total_time", MEASURES["total_time"], ("series", "total_time")),
        ),
    ),
    Kind(
        key="table",
        label="Table",
        description="A row per project, per assignee or per value of a field: its work items pending, in progress, "
        "completed, cancelled and overdue, or completed with their time in progress. Each column's label can be "
        "renamed.",
        width=12,
        height=2,
        data=table_data,
        options=(TABLE_ROWS, TABLE_COLUMNS),
        # "completed" is a column of both, so its label is one for both.
        figures=tuple(Figure(key, label, () if key == "completed" else ("columns", "states")) for key, label in COLUMNS)
        + tuple(Figure(key, label, ("columns", "measures")) for key, label in TIME_COLUMNS if key != "completed"),
    ),
    Kind(
        key="list",
        label="Work item list",
        description="The work items themselves, in the order chosen, each a link to it in Plane.",
        width=6,
        height=2,
        data=list_data,
        options=(LIST_SORT, LIST_SIZE),
        parts=("columns",),
    ),
    Kind(
        key="checklist",
        label="Checklist",
        description="A row for each choice field you pick, such as the documents of a file, and how many work items "
        "have each of its values, none, or a date beside it that is past or near.",
        width=12,
        height=3,
        data=checklist_data,
        parts=("checklist",),
    ),
    Kind(
        key="leaderboard",
        label="Leaderboard",
        description="The members of its projects ranked by a measure of the work items assigned to them: the "
        "most, or the fewest, work items, completed, or time in progress.",
        width=4,
        height=2,
        data=leaderboard_data,
        options=(MEASURE, LEADER_ORDER, LEADER_SIZE),
    ),
    Kind(
        key="team",
        label="Me and the team",
        description="Your average time in progress beside the team's, over the last 7, 30 and 60 days, and whether "
        "you are faster or slower: of the work items completed in each, yours are those assigned to you.",
        width=6,
        height=2,
        data=team_data,
        filters=False,
    ),
    Kind(
        key="people",
        label="Each person and the team",
        description="A row for each person: their average time in progress over the last 7, 30 and 90 days, "
        "against the team's and against their own in the stretch just before, faster or slower.",
        width=12,
        height=3,
        data=people_data,
        options=(PEOPLE_SIZE,),
        filters=False,
    ),
    Kind(
        key="modules",
        label="Modules by assignee",
        description="A row for each module: how many of its work items are completed, and under it each person "
        "they are assigned to with their own share completed.",
        width=12,
        height=3,
        data=modules_data,
        options=(MODULE_SIZE,),
    ),
):
    register(_kind)


def kind_of(key):
    kind = KINDS.get(key) if isinstance(key, str) else None
    if kind is None:
        raise invalid("kind", f'There is no widget kind "{key}". The kinds are: {", ".join(KINDS)}.')
    return kind


def kinds_list(workspace=None, fields=None):
    """The kinds with their options. With fields (the keys of the fields a dashboard's project carries), the
    fields a kind offers to count by are those only."""
    return [
        {
            "kind": k.key,
            "label": k.label,
            "description": k.description,
            "width": k.width,
            "height": k.height,
            "filters": k.filters,
            "options": [option.as_dict(workspace, fields) for option in k.options],
            "parts": list(k.parts),
            "figures": [figure.as_dict() for figure in k.figures],
        }
        for k in KINDS.values()
    ]


def choices():
    """The filters' choices in words, for the widget editor."""
    return {
        "periods": [{"id": key, "label": value[0]} for key, value in PERIODS.items()],
        "assignees": [{"id": key, "label": label} for key, label in ASSIGNEES.items()],
        "state_groups": list(GROUPS),
        "priorities": list(PRIORITIES),
        "hows": [{"id": key, "label": label} for key, label in widget_fields.HOWS.items()],
        "matches": [{"id": key, "label": label} for key, label in widget_fields.MATCHES.items()],
        "marks": [{"id": key, "label": label} for key, label in widget_checks.WORDS.items()],
        "list_columns": widget_lists.offered(),
    }


LOOKS = ("period", "quarter_a", "quarter_b", "split")  # what a look may change


def config_of(access, widget, look=None):
    """(the widget's kind, its settings as it counts with them): its own, with a look ({"period": …}, or the two
    quarters of a kind that compares them) those of another stretch of time, and its dashboard's project and
    times."""
    kind = KINDS.get(widget.kind)
    if kind is None:
        raise TeamosError(
            f'This widget is of a kind TeamOS no longer has ("{widget.kind}"): remove it.',
            code="unknown_kind",
            status=409,
        )
    config = kind.clean(access.workspace, widget.config or {}, strict=False)
    own = {option.key: option for option in kind.options}
    for key, value in (look or {}).items():
        if key in own:  # an option of the kind, checked as one
            config[key] = own[key].clean({key: value}, access.workspace)
        elif key == "period":
            if value not in PERIODS:
                raise invalid("period", f"Period: choose one of {', '.join(PERIODS)}.")
            if kind.filters:
                config["period"] = value
    # Every kind counts its dashboard's project, with or without the filters, and times as its dashboard does.
    dashboard = widget.dashboard
    config["clock"] = (dashboard.time_start, dashboard.time_end) if dashboard.time_start else None
    project_id = widget.dashboard.project_id
    config["projects"] = [str(project_id)] if project_id else []
    return kind, config


def data(access, widget, look=None):
    """The widget's figures for this viewer, of its dashboard's project (none: all of the viewer's). With a
    look, those of another stretch of time than the widget's own: nothing is saved."""
    kind, config = config_of(access, widget, look)
    return {"widget": widget.id, "kind": kind.key, **kind.data(looking_at(access, widget.dashboard), config)}
