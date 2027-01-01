# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Several choice fields counted side by side: the documents of a party, the steps of a handover (ADR 0047).

A row is a choice field, with the date field beside it when it has one (a licence and when it expires). What is
counted of it is named by marks:

    none            the work item has no value for the field, and is one that is asked for it (asked_of)
    is:<option>     the field has this value
    past            the date beside it is before today
    d30, d60, d90   the date beside it is in the next 30 days, in 31 to 60, in 61 to 90

A checklist (the "checklist" kind) is a table of such rows, each of its columns counting the work items that meet
any of its marks. A work item whose date is past is counted in the column of the past ones alone: a licence that
was checked and has expired since is not a checked licence. The same marks say what is outstanding on one work item
(outstanding(), a column of the work item list).
"""

from collections import defaultdict
from dataclasses import dataclass, field as attribute

from .errors import TeamosError
from .field_values import zone_of
from .models import FieldOption, FieldValue, WorkItemTemplate, WorkItemTemplateField
from .permissions import workspace_today
from .plane import IssueLabel
from .widget_fields import NO_VALUE, named, named_many

NONE, PAST, IS = "none", "past", "is:"
WINDOWS = {"d30": (0, 30), "d60": (31, 60), "d90": (61, 90)}  # days from today, both ends in
DATES = (PAST, *WINDOWS)
WORDS = {
    NONE: NO_VALUE,
    PAST: "Past its date",
    "d30": "In the next 30 days",
    "d60": "In 31 to 60 days",
    "d90": "In 61 to 90 days",
}
MAX_ROWS, MAX_COLUMNS, MAX_LABEL = 20, 8, 40


def invalid(field, message):
    return TeamosError(message, code="invalid", status=400, fields={field: message})


# ---- the settings ----------------------------------------------------------------------------------------
def in_use(workspace, key, types):
    found = named(workspace, key) if isinstance(key, str) and key else None
    return found if found is not None and found.retired_at is None and found.type in types else None


def clean_rows(workspace, raw, strict=True):
    """[{field, date}] by key, checked: a choice field of the workspace each, once, and the date beside it or "".
    Saved ones are read as they are: a field that has gone since says so in its row."""
    raw = raw or []
    if not isinstance(raw, list) or not all(isinstance(row, dict) for row in raw):
        if strict:
            raise invalid("rows", "Rows: a list, each with a field and, if it has one, its date.")
        return []
    if strict and len(raw) > MAX_ROWS:
        raise invalid("rows", f"Rows: {MAX_ROWS} at most.")
    out = []
    for row in raw:
        key, date = row.get("field"), row.get("date") or ""
        if not strict:
            if isinstance(key, str) and isinstance(date, str):
                out.append({"field": key, "date": date})
            continue
        found = in_use(workspace, key, ("choice",))
        if found is None:
            raise invalid("rows", "Rows: each is a choice field of the workspace.")
        if found.key in [made["field"] for made in out]:
            raise invalid("rows", f'Rows: "{found.label}" is there twice.')
        if date and in_use(workspace, date, ("date", "datetime")) is None:
            raise invalid("rows", f'Rows: the date of "{found.label}" is a date field of the workspace, or none.')
        out.append({"field": found.key, "date": date})
    return out


def options_of(workspace, rows):
    """The options of the rows' fields in their order, each once whatever its case: what the marks may name."""
    known = named_many(workspace, [row["field"] for row in rows])
    fields = [known[row["field"]] for row in rows if row["field"] in known]
    labels = defaultdict(list)
    for field_id, label in (
        FieldOption.objects.filter(field__in=fields, retired_at__isnull=True)
        .order_by("position")
        .values_list("field_id", "label")
    ):
        labels[field_id].append(label)
    out = {}
    for found in fields:
        for label in labels[found.id]:
            out.setdefault(label.lower(), label)
    return list(out.values())


def clean_marks(workspace, raw, rows, what, strict=True):
    """The marks something counts, checked against what its rows can say, each once."""
    raw = raw or []
    if not strict:
        return [mark for mark in raw if isinstance(mark, str)] if isinstance(raw, list) else []
    if not isinstance(raw, list) or not raw or not all(isinstance(mark, str) for mark in raw):
        raise invalid("counts", f"{what}: choose what it counts.")
    options = {label.lower(): label for label in options_of(workspace, rows)}
    out = []
    for mark in raw:
        if mark.startswith(IS):
            label = options.get(" ".join(mark[len(IS) :].split()).lower())
            if label is None:
                raise invalid("counts", f'{what}: no field of its rows has the option "{mark[len(IS) :]}".')
            mark = IS + label
        elif mark not in WORDS:
            raise invalid("counts", f"{what}: choose from {', '.join(WORDS)}, or is:<an option>.")
        elif mark in DATES and not any(row["date"] for row in rows):
            raise invalid("counts", f'{what}: "{WORDS[mark]}" needs a row with a date beside its field.')
        if mark not in out:
            out.append(mark)
    return out


def clean_checklist(workspace, config, strict=True):
    """A checklist's rows and columns, checked. No columns: one for each option, one for no value, and with a
    date beside a row, those past it and those in the next 30 days."""
    rows = clean_rows(workspace, config.get("rows"), strict)
    if strict and not rows:
        raise invalid("rows", "Rows: choose at least one choice field.")
    raw = config.get("columns") or []
    if not isinstance(raw, list) or not all(isinstance(column, dict) for column in raw):
        if strict:
            raise invalid("columns", "Columns: a list, each with a label and what it counts.")
        raw = []
    if strict and len(raw) > MAX_COLUMNS:
        raise invalid("columns", f"Columns: {MAX_COLUMNS} at most.")
    columns = []
    for n, column in enumerate(raw, 1):
        label = column.get("label") or ""
        if not isinstance(label, str) or len(label.strip()) > MAX_LABEL:
            raise invalid("columns", f"Columns: a label is a text of up to {MAX_LABEL} characters.")
        what = f'Column "{label.strip()}"' if label.strip() else f"Column {n}"
        counts = clean_marks(workspace, column.get("counts"), rows, what, strict)
        columns.append({"label": label.strip(), "counts": counts})
    return {"rows": rows, "columns": columns}


def clean_outstanding(workspace, raw, strict=True):
    """What the Outstanding column of a list looks at: {rows, counts}, or None when it is not asked for."""
    if not isinstance(raw, dict) or not raw.get("rows"):
        return None
    rows = clean_rows(workspace, raw.get("rows"), strict)
    return {"rows": rows, "counts": clean_marks(workspace, raw.get("counts"), rows, "Outstanding", strict)}


# ---- what the fields say ------------------------------------------------------------------------------------
@dataclass
class Row:
    key: str
    label: str
    dated: bool
    asked: set = attribute(default_factory=set)  # the work items asked for the field
    values: dict = attribute(default_factory=dict)  # {work item: the option's label}
    days: dict = attribute(default_factory=dict)  # {work item: how many days from today its date is}

    def meeting(self, mark):
        """The ids of the work items a mark counts in this row."""
        if mark == NONE:
            return {item for item in self.asked if item not in self.values}
        if mark.startswith(IS):
            wanted = mark[len(IS) :].lower()
            return {item for item, label in self.values.items() if label.lower() == wanted}
        if mark == PAST:
            return {item for item, days in self.days.items() if days < 0}
        low, high = WINDOWS.get(mark, (1, 0))
        return {item for item, days in self.days.items() if low <= days <= high}


def asked_of(items, fields):
    """{field id: the ids of the work items asked for it}. A template puts its labels on the work items it makes, so
    one that carries every label of a template is asked for that template's fields and no others: an insurer is not
    missing a workshop's certificate. One that matches no template with labels is asked for all of them."""
    projects = dict(items.values_list("id", "project_id"))
    templates = {}
    for template in WorkItemTemplate.objects.filter(
        project_id__in=set(projects.values()), deleted_at__isnull=True
    ).prefetch_related("labels"):
        labels = {label.id for label in template.labels.all()}
        if labels:
            templates[template.id] = (template.project_id, labels)
    uses = defaultdict(set)
    for template_id, field_id in WorkItemTemplateField.objects.filter(template_id__in=templates).values_list(
        "template_id", "field_id"
    ):
        uses[template_id].add(field_id)
    carried = defaultdict(set)
    if templates:
        for issue_id, label_id in IssueLabel.objects.filter(
            issue_id__in=items.values("id"), deleted_at__isnull=True
        ).values_list("issue_id", "label_id"):
            carried[issue_id].add(label_id)
    out = {field_id: set() for field_id in fields}
    for item, project in projects.items():
        own = [uses[key] for key, (of, labels) in templates.items() if of == project and labels <= carried[item]]
        theirs = set().union(*own) if own else set(fields)
        for field_id in theirs & set(fields):
            out[field_id].add(item)
    return out


def read(workspace, items, rows):
    """([Row], the keys of the rows whose field has gone): what the fields of these rows say of the work items."""
    today, zone = workspace_today(workspace), zone_of(workspace)
    known = named_many(workspace, [key for row in rows for key in (row["field"], row["date"]) if key])
    choices = {row["field"]: known.get(row["field"]) for row in rows}
    dates = {row["date"]: known.get(row["date"]) for row in rows if row["date"]}
    gone = [key for key, found in choices.items() if found is None]
    fields = {f.id for f in (*choices.values(), *dates.values()) if f is not None}
    asked = asked_of(items, {f.id for f in choices.values() if f is not None})
    values, days = defaultdict(dict), defaultdict(dict)
    for field_id, item, label, date, moment in FieldValue.objects.filter(
        field_id__in=fields, issue_id__in=items.values("id")
    ).values_list("field_id", "issue_id", "value_option__label", "value_date", "value_datetime"):
        if label is not None:
            values[field_id][item] = label
        elif date is not None or moment is not None:
            days[field_id][item] = ((date or moment.astimezone(zone).date()) - today).days
    out = []
    for row in rows:
        found, date = choices[row["field"]], dates.get(row["date"])
        if found is None:
            continue
        out.append(
            Row(
                key=found.key,
                label=found.label,
                dated=date is not None,
                asked=asked[found.id],
                values=values[found.id],
                days=days[date.id] if date is not None else {},
            )
        )
    return out, gone


# ---- the checklist ------------------------------------------------------------------------------------------
def columns_of(workspace, config):
    """The columns a checklist shows: its own, or one for each thing its rows can say."""
    columns = config["columns"]
    if not columns:
        marks = [IS + label for label in options_of(workspace, config["rows"])] + [NONE]
        if any(row["date"] for row in config["rows"]):
            marks += [PAST, "d30"]
        columns = [{"label": "", "counts": [mark]} for mark in marks]
    return [{"label": column["label"] or said(column["counts"]), "counts": column["counts"]} for column in columns]


def said(marks):
    return ", ".join(WORDS.get(mark) or mark[len(IS) :] for mark in marks)


def cell(row, counts, past_apart):
    """The work items one column counts in one row; None where it asks only of a date the row has not."""
    if not row.dated and all(mark in DATES for mark in counts):
        return None
    found = set().union(*(row.meeting(mark) for mark in counts)) if counts else set()
    return found - row.meeting(PAST) if past_apart and PAST not in counts else found


def cells(workspace, items, config):
    """(the columns, [(Row, [its cells])], the rows whose field has gone)."""
    columns = columns_of(workspace, config)
    past_apart = any(PAST in column["counts"] for column in columns)
    rows, gone = read(workspace, items, config["rows"])
    return columns, [(row, [cell(row, c["counts"], past_apart) for c in columns]) for row in rows], gone


def tone(counts):
    return "danger" if PAST in counts else "warning" if "d30" in counts else None


def checklist(workspace, items, config):
    columns, found, gone = cells(workspace, items, config)
    rows = [
        {"id": row.key, "label": row.label, "cells": [None if c is None else len(c) for c in counted]}
        for row, counted in found
    ]
    return {
        "columns": [{"id": str(n), "label": c["label"], "tone": tone(c["counts"])} for n, c in enumerate(columns)],
        "rows": rows,
        "total": items.count(),
        "notes": [f'The field "{key}" is no longer in the workspace: change the rows.' for key in gone],
    }


def behind(workspace, items, config, row_key, column_id):
    """(what a cell of a checklist is called, the ids of its work items), or None when it has no such cell."""
    columns, found, _gone = cells(workspace, items, config)
    if not str(column_id).isdigit() or int(column_id) >= len(columns):
        return None
    for row, counted in found:
        if row.key == row_key and counted[int(column_id)] is not None:
            return f"{row.label}: {columns[int(column_id)]['label']}", counted[int(column_id)]
    return None


def outstanding(workspace, items, asked):
    """{work item id: the labels of the rows something is outstanding on, in their order}."""
    rows, _gone = read(workspace, items, asked["rows"])
    out = defaultdict(list)
    for row in rows:
        for item in set().union(*(row.meeting(mark) for mark in asked["counts"])) if asked["counts"] else ():
            out[item].append(row.label)
    return out
