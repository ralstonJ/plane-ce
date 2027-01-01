# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""The columns of a dashboard's Work item list, and the orders it takes beyond Plane's own (ADR 0047).

With no column chosen, the list shows each work item with its state, priority, assignees and due date under it.
With columns ("columns": clean_columns()), it is a table: the company's own fields, by their keys, and what Plane
keeps of a work item (PLANE_COLUMNS), in the order chosen. Two of these are worked out: how many days it has been
in its state, from Plane's own record of state changes, and what is outstanding on it, which of several choice
fields have no value, a value chosen, or a date that is past or near (widget_checks.py).
"""

from collections import defaultdict

from django.db.models import DateTimeField, F, OuterRef, Subquery
from django.db.models.functions import Coalesce

from . import widget_checks
from .errors import TeamosError
from .field_values import person_name, shown, zone_of
from .models import Field, FieldValue
from .permissions import workspace_today
from .plane import IssueActivity, IssueLabel
from .widget_fields import COLUMNS, PREFIX, key_of, named, named_many

STATE, LABELS, PRIORITY, PEOPLE = "plane:state", "plane:labels", "plane:priority", "plane:assignees"
DUE, WAITING, OUTSTANDING = "plane:due", "plane:waiting", "plane:outstanding"
PLANE_COLUMNS = {
    STATE: "State",
    LABELS: "Labels",
    PRIORITY: "Priority",
    PEOPLE: "Assignees",
    DUE: "Due",
    WAITING: "Days in its state",
    OUTSTANDING: "Outstanding",
}
MAX_COLUMNS = 6
DATES = ("date", "datetime")


def invalid(field, message):
    return TeamosError(message, code="invalid", status=400, fields={field: message})


# ---- the settings --------------------------------------------------------------------------------------------
def clean_list(workspace, config, strict=True):
    """A list's columns and what its Outstanding column looks at, checked. Saved ones are read as they are: the
    column of a field that has gone is not shown."""
    raw = config.get("columns") or []
    if not isinstance(raw, list) or not all(isinstance(key, str) for key in raw):
        if strict:
            raise invalid("columns", "Columns: a list of fields, by their keys.")
        raw = []
    if strict and len(raw) > MAX_COLUMNS:
        raise invalid("columns", f"Columns: {MAX_COLUMNS} at most.")
    columns = []
    for key in raw:
        if strict and key not in PLANE_COLUMNS:
            field = named(workspace, key)
            if field is None or field.retired_at is not None:
                raise invalid("columns", "Columns: choose fields of the workspace, or what Plane keeps.")
        if key not in columns:
            columns.append(key)
    outstanding = widget_checks.clean_outstanding(workspace, config.get("outstanding"), strict)
    if strict and OUTSTANDING in columns and outstanding is None:
        raise invalid("outstanding", "Outstanding: choose the fields it looks at.")
    return {"columns": columns, "outstanding": outstanding if OUTSTANDING in columns else None}


# ---- its order -----------------------------------------------------------------------------------------------
def date_choices(workspace):
    """The orders a list offers besides its own: by a date field in use, the soonest first."""
    rows = Field.objects.filter(workspace=workspace, retired_at__isnull=True, type__in=DATES)
    return tuple((PREFIX + f.key, f"{f.label}, soonest first") for f in sorted(rows, key=lambda f: f.label.lower()))


def since():
    """When a work item came into the state it is in: its last change of state, or when it was created."""
    changes = IssueActivity.objects.filter(issue_id=OuterRef("pk"), field="state", deleted_at__isnull=True)
    last = Subquery(changes.order_by("-created_at").values("created_at")[:1], output_field=DateTimeField())
    return Coalesce(last, F("created_at"))


def ordered(workspace, items, sort):
    """The work items by how long they have been in their state, or by a date field; None for another order."""
    if sort == "waiting":
        return items.annotate(in_state_since=since()).order_by("in_state_since", "id")
    key = key_of(sort)
    if key is None:
        return None
    field = named(workspace, key)
    if field is None or field.type not in DATES:
        return items.order_by("-created_at", "id")
    value = FieldValue.objects.filter(issue_id=OuterRef("pk"), field=field).values(COLUMNS[field.type])[:1]
    return items.annotate(by_date=Subquery(value)).order_by(F("by_date").asc(nulls_last=True), "-created_at", "id")


# ---- what the columns say ------------------------------------------------------------------------------------
def table(access, items, rows, config, people):
    """(the columns as [{id, label, type}], {work item id: {column id: what it says}}) for the rows shown, which
    are of items; people is {work item id: [names]}."""
    workspace, chosen = access.workspace, config["columns"]
    asked = [key for key in chosen if key not in PLANE_COLUMNS]
    known = named_many(workspace, asked) if asked else {}
    fields = {key: known.get(key) for key in asked}
    columns = [
        {"id": key, "label": PLANE_COLUMNS[key], "type": key.split(":")[1]}
        if key in PLANE_COLUMNS
        else {"id": key, "label": fields[key].label, "type": fields[key].type}
        for key in chosen
        if key in PLANE_COLUMNS or fields[key] is not None
    ]
    ids = [row.id for row in rows]
    said = {row_id: {} for row_id in ids}
    by_id = {field.id: (key, field) for key, field in fields.items() if field is not None}
    for value in FieldValue.objects.filter(issue_id__in=ids, field_id__in=by_id).select_related(
        "value_option", "value_user", "field__workspace"
    ):
        key, field = by_id[value.field_id]
        said[value.issue_id][key] = shown(field, value, ())["text"]
    own = {
        STATE: lambda row: row.state.name if row.state else "",
        PRIORITY: lambda row: row.priority,
        PEOPLE: lambda row: ", ".join(people.get(row.id, [])),
        DUE: lambda row: row.target_date,
    }
    if LABELS in chosen:
        labels = defaultdict(list)
        live = IssueLabel.objects.filter(issue_id__in=ids, deleted_at__isnull=True, label__deleted_at__isnull=True)
        for issue_id, name in live.order_by("label__name").values_list("issue_id", "label__name"):
            labels[issue_id].append(name)
        own[LABELS] = lambda row: ", ".join(labels[row.id])
    if WAITING in chosen:
        today, zone = workspace_today(workspace), zone_of(workspace)
        moments = dict(items.filter(id__in=ids).annotate(in_state_since=since()).values_list("id", "in_state_since"))
        own[WAITING] = lambda row: max(0, (today - moments[row.id].astimezone(zone).date()).days)
    if OUTSTANDING in chosen and config["outstanding"]:
        left = widget_checks.outstanding(workspace, items.filter(id__in=ids), config["outstanding"])
        own[OUTSTANDING] = lambda row: left.get(row.id, [])
    for row in rows:
        for key, tell in own.items():
            if key in chosen:
                said[row.id][key] = tell(row)
    return columns, said


def offered():
    """What Plane keeps that a list may show, for the widget editor."""
    return [{"key": key, "label": label} for key, label in PLANE_COLUMNS.items()]


def names_of(rows):
    """{work item id: the names of those assigned to it, by name}, from its live assignee rows."""
    people = defaultdict(list)
    for row in rows:
        people[row.issue_id].append(person_name(row.assignee))
    return {key: sorted(found, key=str.lower) for key, found in people.items()}
