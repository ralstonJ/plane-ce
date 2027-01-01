# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""The work items behind a figure of a widget: what a click on a number, a bar or a point of a line opens.

    count        the work items its measure counts over its period
    bar          the work items of one bar (?bar=<the bar's id>; "none" for the unassigned, or for those a field
                 has no value on)
    bar_rows     the work items of one bar (?bar=<the state's name, the assignee's id, or the id of a field's value;
                 "none" as for a bar>)
    checklist    the work items of one cell (?bar=<the key of its row's field>&point=<its column's place from 0>)
    line         the work items of one point (?point=<its place from 0>), a group a line
    sprint_flow  the work items closed in and added to the sprint at one point (sprint_widgets.py)
    sprint_bars  the same of one sprint (?point=<its place from 0>), a group a bar, in the bars' order

They are counted again as the widget counts them (widgets.py), for whoever is looking, so the list is the figure:
the same filters, the same period (or the look the page is on), the same project. Each group has its total and its
work items, the newest first, up to SHOWN of them. A kind adds its own with ITEMS[kind] = a function of
(access, config, element) that returns [(id, label, the work items or their ids)].
"""

import datetime
import uuid
from collections import defaultdict

from django.utils import timezone

from . import widget_checks, widget_fields, widgets
from .field_values import person_name
from .plane import IssueAssignee, User, WorkspaceMember
from .widgets import invalid

SHOWN = 100
NONE = "none"


def rows_of(access, found):
    """{total, work_items, more} of a set of work items (a queryset of them, or their ids): only those the viewer
    could open, the newest first."""
    items = widgets.counted_work_items(access)
    if not hasattr(found, "values_list"):
        found = items.filter(id__in=list(found))
    total = found.count()
    shown = list(found.select_related("project", "state").order_by("-created_at", "id")[:SHOWN])
    people = defaultdict(list)
    for row in IssueAssignee.objects.filter(issue_id__in=[i.id for i in shown], deleted_at__isnull=True).select_related(
        "assignee"
    ):
        people[row.issue_id].append(person_name(row.assignee))
    return {
        "total": total,
        "work_items": [
            {
                "id": item.id,
                "key": f"{item.project.identifier}-{item.sequence_id}",
                "name": item.name,
                "state": item.state.name if item.state else None,
                "state_group": item.state.group if item.state else None,
                "assignees": sorted(people[item.id], key=str.lower),
                "created": item.created_at,
                "completed": item.completed_at,
            }
            for item in shown
        ],
        "more": max(0, total - len(shown)),
    }


def a_uuid(value, field, what):
    try:
        return uuid.UUID(str(value))
    except ValueError:
        raise invalid(field, what) from None


def count_items(access, config, element):
    items, _ = widgets.scoped(access, {**config, "period": "all"})
    measure = config["measure"]
    found = widgets.per_item(items, measure, *widgets.window(config["period"], timezone.now()), config.get("clock"))
    return [(measure, widgets.MEASURES[measure], found.keys())]


def bar_items(access, config, element):
    items, _ = widgets.scoped(access, config)
    by, bar = config["by"], element.get("bar")
    choose = "Bar: the id of one of the chart's bars."
    if by == "state_group" and bar in widgets.GROUPS:
        return [(bar, widgets.GROUP_WORDS[bar], items.filter(state__group=bar))]
    if by == "priority" and bar in widgets.PRIORITIES:
        return [(bar, f"{widgets.PRIORITY_WORDS[bar]} priority", items.filter(priority=bar))]
    if by == "project" and bar:
        # Named only where the person may read it: a project they are not in is never named.
        mine = widgets.visible_projects(access.user, access.workspace)
        project = mine.filter(id=a_uuid(bar, "bar", choose)).first()
        return [(bar, project.name if project else "A project", items.filter(project_id=bar))]
    if by == "label" and bar == NONE:
        return [(NONE, widgets.NO_LABEL, widgets.unlabelled(items))]
    if by == "label" and bar:
        return [(bar, bar, widgets.labelled_with(items, bar))]
    if by == "assignee":
        return assignee_bar(access, items, bar, choose)
    if widget_fields.key_of(by):
        return field_bar(access, items, by, bar, choose)
    raise invalid("bar", choose)


def field_bar(access, items, by, bar, choose):
    """The work items behind the bar of one value of a field, or behind the bar of those it has no value on."""
    field = widget_fields.by_field(access.workspace, by)
    found = widget_fields.behind(items, field, bar) if field is not None and bar else None
    if found is None:
        raise invalid("bar", choose)
    return [(bar, *found)]


def assignee_bar(access, items, bar, choose):
    """The work items behind an assignee's bar, or behind the bar of those nobody is assigned to."""
    if bar == NONE:
        return [(NONE, "Unassigned", widgets.unassigned(items))]
    if bar:
        theirs = widgets.assignments(items, access).filter(assignee_id=a_uuid(bar, "bar", choose)).values("issue_id")
        # Named only as someone of this workspace, or the assignee of a work item the person may read.
        known = theirs.exists() or WorkspaceMember.objects.filter(workspace=access.workspace, member_id=bar).exists()
        person = User.objects.filter(id=bar).first() if known else None
        return [(bar, person_name(person) if person else "Former member", items.filter(id__in=theirs))]
    raise invalid("bar", choose)


def rows_items(access, config, element):
    """Behind a bar of the horizontal chart: the work items in that state, or the open ones of that assignee."""
    items, _ = widgets.scoped(access, config)
    bar, choose = element.get("bar"), "Bar: the id of one of the chart's bars."
    if config["show"] == "open_assignee":
        return assignee_bar(access, widgets.open_only(items), bar, choose)
    if widget_fields.key_of(config["show"]):
        return field_bar(access, items, config["show"], bar, choose)
    if not bar or not items.filter(state__name=bar).exists():
        raise invalid("bar", choose)
    return [(bar, bar, items.filter(state__name=bar))]


def checklist_items(access, config, element):
    items, _ = widgets.scoped(access, config)
    row, column = element.get("bar"), element.get("point")
    found = widget_checks.behind(access.workspace, items, config, row, column) if row and column else None
    if found is None:
        raise invalid("bar", "Bar and point: the row and the column of one of the checklist's figures.")
    return [(f"{row}:{column}", *found)]


def point_in(element, points):
    try:
        point = int(element.get("point"))
    except (TypeError, ValueError):
        point = -1
    if not 0 <= point < points:
        raise invalid("point", "Point: the place of one of the chart's points, counted from 0.")
    return point


def line_items(access, config, element):
    series, timed = config["series"], config["series"] in widgets.TIMES
    items, _ = widgets.scoped(access, {**config, "period": "all"} if timed else config)
    _, days, zone = widgets.buckets(access, items, config["period"])
    point, now = point_in(element, len(days)), timezone.now()
    starts = [datetime.datetime.combine(day, datetime.time.min, tzinfo=zone) for day in days]
    start, end = starts[point], min(now, starts[point + 1]) if point + 1 < len(starts) else now
    if timed:
        found = widgets.per_item(items, series, start, end, config.get("clock"))
        return [(series, widgets.labelled(config, series, widgets.MEASURES[series]), found.keys())]
    completed = widgets.completed_within(items, start, end)
    if series == "flow":
        return [
            (
                "created",
                widgets.labelled(config, "created", "Created"),
                widgets.within(items, "created_at", start, end),
            ),
            ("completed", widgets.labelled(config, "completed", "Completed"), completed),
        ]
    # A line a project, as the chart draws them: the same lines, the rest together as "Other projects".
    lines = [(row["id"], row["label"]) for row in widgets.line_data(access, config)["series"]]
    own = [key for key, _ in lines if key != "other"]
    return [
        (key, label, completed.exclude(project_id__in=own) if key == "other" else completed.filter(project_id=key))
        for key, label in lines
    ]


ITEMS = {
    "count": count_items,
    "bar": bar_items,
    "bar_rows": rows_items,
    "line": line_items,
    "checklist": checklist_items,
}


def behind(access, widget, look, element):
    """{groups: [{id, label, total, work_items, more}]}: the work items behind one figure of a widget, for this
    viewer and this look."""
    kind, config = widgets.config_of(access, widget, look)
    find = ITEMS.get(kind.key)
    if find is None or (kind.key == "bar" and config["by"] == "age"):
        raise invalid(None, f'"{kind.label}" has no list of work items behind its figures.')
    access = widgets.looking_at(access, widget.dashboard)
    return {
        "groups": [
            {"id": key, "label": label, **rows_of(access, found)} for key, label, found in find(access, config, element)
        ]
    }
