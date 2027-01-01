# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""The company's own fields in the dashboards' widgets (ADR 0046).

Plane keeps a state, a priority, assignees and a project of a work item, and the widgets counted by those alone.
What a company adds as fields (models/fields.py: the outcome of a visit, a location, a surveyor) is counted too:

- by a field: a bar, or a table's row, for each value the field has on the work items counted ("field:<key>"
  where a kind asks what to count by: by_choices(), groups(), behind()). A choice field's values are its options,
  a text field's the texts whatever their case, their spacing and a full stop at their end, a person field's the
  people, a checkbox's Yes and No. A number, a date and a date and time have too many values to be bars, and are
  not offered.
- only where a field has a value: up to MAX_WHERE conditions every counting kind takes with its filters
  ("where": clean_where(), matching()), all of which a work item must meet. A date is asked where it falls from
  today: past, not past, within so many days, or further away. A condition may also ask of two things
  Plane keeps, by their names: a work item's state and its labels (PLANE_ASKED). The filters know a state by its
  group alone, and "In review" and "On hold" are both started.

A field is named by its key, as a dashboard's two time fields are, so a dashboard copied to another workspace
counts the field of that key there. The values are read from teamos_field_value where they are, for the work
items the widget already counts for whoever is looking (widgets.counted_work_items), so nobody is counted a value
of a work item they are not counted.
"""

import datetime
import hashlib
import operator
import re
import uuid
from collections import Counter
from functools import reduce

from django.db.models import Count, F, Q

from .errors import TeamosError
from .field_values import person_name, zone_of
from .models import Field, FieldOption, FieldValue
from .permissions import workspace_today
from .plane import IssueLabel, Label, State, User

PREFIX = "field:"
# The types a widget counts by, each with the column its values are in.
BY_COLUMNS = {"choice": "value_option_id", "text": "value_text", "person": "value_user_id", "checkbox": "value_bool"}
COLUMNS = {**BY_COLUMNS, "number": "value_number", "date": "value_date", "datetime": "value_datetime"}
NO_VALUE = "No value"
PLANES = ("state", "priority", "assignee", "project")  # the labels of what Plane itself is counted by
YES_NO = {True: "Yes", False: "No"}
HOWS = {
    "is": "is",
    "is_not": "is not",
    "contains": "contains",
    "past": "is before today",
    "not_past": "is not before today",
    "within": "is in the next (days)",
    "beyond": "is further away than (days)",
    "any": "has a value",
    "none": "has no value",
}
DAYS = ("within", "beyond")  # the ones whose value is a number of days from today
VALUED = ("is", "is_not", "contains", *DAYS)  # the ones that compare with a value
DATED = ("past", "not_past", *DAYS)  # the ones asked of a date
MAX_DAYS = 3650
# What each type may be asked: the rest only whether it has a value.
ASKED = {
    "text": ("is", "is_not", "contains", "any", "none"),
    "choice": ("is", "is_not", "any", "none"),
    "checkbox": ("is", "is_not", "any", "none"),
    "date": (*DATED, "any", "none"),
    "datetime": (*DATED, "any", "none"),
}
# What Plane keeps of a work item that a condition asks of by name, under keys no field has: their label and what
# they may be asked. Every work item has a state.
STATE, LABEL = "plane:state", "plane:label"
PLANE_ASKED = {STATE: ("State", ("is", "is_not")), LABEL: ("Label", ("is", "is_not", "any", "none"))}
TYPE_WORDS = {"datetime": "date and time"}  # a type in words, where it is not its own name
MATCHES = {"all": "All of them must be met", "any": "One of them is enough"}
MAX_WHERE = 10
VALUE_LIMIT = 255


def invalid(field, message):
    return TeamosError(message, code="invalid", status=400, fields={field: message})


def key_of(by):
    """The key in "field:<key>", or None for anything else."""
    return by[len(PREFIX) :] if isinstance(by, str) and by.startswith(PREFIX) and len(by) > len(PREFIX) else None


def named(workspace, key):
    """The workspace's field of this key: the one in use, or the last one retired, whose values stay readable."""
    rows = Field.objects.filter(workspace=workspace, key=key)
    return rows.order_by(F("retired_at").desc(nulls_first=True)).first()


def named_many(workspace, keys):
    """{key: the field named() finds} for these keys, in one query; a key no field has is not in it."""
    rows = Field.objects.filter(workspace=workspace, key__in=set(keys))
    out = {}
    for field in rows.order_by(F("retired_at").desc(nulls_first=True)):
        out.setdefault(field.key, field)
    return out


def by_field(workspace, by):
    """The field a kind counts by, when what it counts by is one ("field:<key>") a widget may count by."""
    key = key_of(by)
    field = named(workspace, key) if key else None
    return field if field is not None and field.type in BY_COLUMNS else None


def by_choices(workspace):
    """What a kind offers to count by besides its own choices: the workspace's fields in use, by label. One
    labelled as a choice of Plane's own (a field called "Project") says it is a field."""
    rows = Field.objects.filter(workspace=workspace, retired_at__isnull=True, type__in=BY_COLUMNS)
    return tuple(
        (PREFIX + f.key, f"{f.label} (field)" if f.label.strip().lower() in PLANES else f.label)
        for f in sorted(rows, key=lambda f: f.label.lower())
    )


def rows_choices(workspace):
    """The same for the horizontal bars, whose choices say what is counted as well ("Work items by state")."""
    rows = Field.objects.filter(workspace=workspace, retired_at__isnull=True, type__in=BY_COLUMNS)
    return tuple((PREFIX + f.key, f"Work items by {f.label}") for f in sorted(rows, key=lambda f: f.label.lower()))


def described(fields):
    """Fields as the widget editor offers them for a condition: [{key, label, type, options, hows}]."""
    fields = sorted(fields, key=lambda f: f.label.lower())
    options = {}
    for field_id, label in (
        FieldOption.objects.filter(field__in=[f.id for f in fields if f.type == "choice"], retired_at__isnull=True)
        .order_by("position")
        .values_list("field_id", "label")
    ):
        options.setdefault(field_id, []).append(label)
    return [
        {
            "key": f.key,
            "label": f"{f.label} (field)" if f.label.strip().lower() in ("state", "label") else f.label,
            "type": f.type,
            "options": options.get(f.id, []),
            "hows": list(ASKED.get(f.type, ("any", "none"))),
        }
        for f in fields
    ]


def described_of_plane(project_ids):
    """The state and the label of these projects' work items, as described() gives a field: a choice, of the
    names the projects use, each once whatever its case. None when there is no project; no label when they have none."""
    names = {
        STATE: State.objects.filter(project_id__in=project_ids).order_by("sequence"),
        LABEL: Label.objects.filter(project_id__in=project_ids, deleted_at__isnull=True).order_by("name"),
    }
    out = []
    for key, rows in names.items():
        options = {}
        for name in rows.values_list("name", flat=True):
            options.setdefault(name.lower(), name)
        if options:
            label, hows = PLANE_ASKED[key]
            out.append(
                {"key": key, "label": label, "type": "choice", "options": list(options.values()), "hows": list(hows)}
            )
    return out


# ---- the values a field has on work items ------------------------------------------------------------------
def held(field):
    """The rows of a field that hold a value: a text of spaces only is none."""
    rows = FieldValue.objects.filter(field=field, **{f"{COLUMNS[field.type]}__isnull": False})
    return rows.exclude(value_text__regex=r"^\s*$") if field.type == "text" else rows


def without(items, field):
    """Those of the work items the field has no value on."""
    return items.exclude(id__in=held(field).values("issue_id"))


def text_key(text):
    """One id for a text whatever its case, its spacing and a full stop at its end ("Declined." is "declined"):
    a field filled by hand or by an import is rarely spelt one way. Short enough to name a bar in an address."""
    same = " ".join(text.split()).rstrip(". ").casefold()
    return hashlib.sha256(same.encode()).hexdigest()[:16]


def group_id(field, raw):
    if field.type == "text":
        return text_key(raw)
    if field.type == "checkbox":
        return "yes" if raw else "no"
    return str(raw)


def labels_of(field, raws):
    """{group id: its label} of a field's values: an option's label, a person's name, Yes or No, a text as most
    of the work items spell it."""
    if field.type == "choice":
        found = dict(FieldOption.objects.filter(field=field, id__in=raws).values_list("id", "label"))
        return {str(raw): found.get(raw, "A removed option") for raw in raws}
    if field.type == "person":
        found = {user.id: person_name(user) for user in User.objects.filter(id__in=raws)}
        return {str(raw): found.get(raw, "Former member") for raw in raws}
    if field.type == "checkbox":
        return {group_id(field, raw): YES_NO[bool(raw)] for raw in raws}
    spelt = {}
    for raw, n in raws.items():
        spelt.setdefault(text_key(raw), Counter())[" ".join(raw.split())] += n
    return {key: min(found, key=lambda said: (-found[said], said)) for key, found in spelt.items()}


def groups(items, field, state_groups):
    """[{id, label, total, counts: {state group: n}}]: the work items by the field's value, in no order. Those the
    field has no value on are not among them (without())."""
    rows = (
        held(field)
        .filter(issue_id__in=items.values("id"))
        .values_list(COLUMNS[field.type], "issue__state__group")
        .annotate(n=Count("issue_id"))
        .order_by()
    )
    counts, raws = {}, Counter()
    for raw, group, n in rows:
        if group not in state_groups:
            continue
        counts.setdefault(group_id(field, raw), dict.fromkeys(state_groups, 0))[group] += n
        raws[raw] += n
    labels = labels_of(field, raws)
    return [
        {"id": key, "label": labels.get(key, NO_VALUE), "total": sum(found.values()), "counts": found}
        for key, found in counts.items()
    ]


def members(items, field):
    """[(group id, label, {the ids of its work items})]: which of the work items have which value."""
    found, raws = {}, Counter()
    rows = held(field).filter(issue_id__in=items.values("id")).values_list(COLUMNS[field.type], "issue_id")
    for raw, issue_id in rows:
        found.setdefault(group_id(field, raw), set()).add(issue_id)
        raws[raw] += 1
    labels = labels_of(field, raws)
    return [(key, labels.get(key, NO_VALUE), ids) for key, ids in found.items()]


def behind(items, field, bar):
    """(the label of one group, its work items), or None when the field has no such group on these work items.
    "none" is the group of those it has no value on."""
    if bar == "none":
        return NO_VALUE, without(items, field)
    rows = held(field).filter(issue_id__in=items.values("id"))
    column = COLUMNS[field.type]
    if field.type == "text":
        raws = [raw for raw in rows.values_list(column, flat=True).distinct() if text_key(raw) == bar]
    elif field.type == "checkbox":
        raws = [bar == "yes"] if bar in ("yes", "no") else []
    else:
        try:
            raws = [uuid.UUID(str(bar))]
        except ValueError:
            raws = []
    rows = rows.filter(**{f"{column}__in": raws})
    if not raws or not rows.exists():
        return None
    labels = labels_of(field, Counter(dict(rows.values_list(column).annotate(n=Count("issue_id")).order_by())))
    return labels.get(group_id(field, raws[0]), NO_VALUE), items.filter(id__in=rows.values("issue_id"))


# ---- conditions: only the work items where a field has a value ---------------------------------------------
def clean_where(workspace, config, strict=True):
    """A widget's conditions, checked: [{field: <key>, how, value}]. Saved ones are read as they are: a field or
    an option that has gone since matches nothing, and the widget's figures say so by being empty."""
    raw = config.get("where") or []
    if not isinstance(raw, list) or not all(isinstance(row, dict) for row in raw):
        if strict:
            raise invalid("where", "Only where: a list of conditions, each with field, how and value.")
        return []
    if strict and len(raw) > MAX_WHERE:
        raise invalid("where", f"Only where: {MAX_WHERE} conditions at most.")
    fields = named_many(workspace, [row["field"] for row in raw if isinstance(row.get("field"), str)]) if strict else {}
    out = []
    for row in raw:
        key, how, value = row.get("field"), row.get("how") or "is", row.get("value")
        value = " ".join(value.split()) if isinstance(value, str) else ""
        if not strict:
            if isinstance(key, str) and how in HOWS:
                out.append({"field": key, "how": how, "value": value if how in VALUED else ""})
            continue
        if isinstance(key, str) and key in PLANE_ASKED:
            out.append({"field": key, "how": how, "value": asked_of_plane(workspace, key, how, value)})
            continue
        field = fields.get(key) if isinstance(key, str) else None
        if field is None or field.retired_at is not None:
            raise invalid("where", "Only where: choose a field of the workspace, or the state or a label.")
        allowed = ASKED.get(field.type, ("any", "none"))
        if how not in allowed:
            kind, offered = TYPE_WORDS.get(field.type, field.type), ", ".join(HOWS[h] for h in allowed)
            raise invalid("where", f'Only where: "{field.label}" is a {kind} field: choose one of {offered}.')
        if how not in VALUED:
            value = ""
        elif how in DAYS:
            value = some_days(field, how, row.get("value"))
        elif not value or len(value) > VALUE_LIMIT:
            raise invalid(
                "where", f'Only where: "{field.label}" {HOWS[how]}: give the value, {VALUE_LIMIT} characters at most.'
            )
        elif field.type == "choice":
            value = an_option(field, value)
        elif field.type == "checkbox":
            if value.lower() not in ("yes", "no"):
                raise invalid("where", f'Only where: "{field.label}" is a checkbox: yes, or no.')
            value = value.lower()
        out.append({"field": field.key, "how": how, "value": value})
    return out


def some_days(field, how, value):
    """The number of days a condition on a date gives, as the text it is saved as."""
    text = str(value).strip() if isinstance(value, (str, int)) and not isinstance(value, bool) else ""
    if not re.fullmatch(r"[0-9]{1,4}", text) or not 1 <= int(text) <= MAX_DAYS:
        raise invalid("where", f'Only where: "{field.label}" {HOWS[how]}: a number of days, 1 to {MAX_DAYS}.')
    return str(int(text))


def asked_of_plane(workspace, key, how, value):
    """The value of a condition on a state or a label, as Plane spells it ("" for one that takes none), or the
    refusal. It does not list the names there are: some may be of a project the person is not in."""
    label, allowed = PLANE_ASKED[key]
    if how not in allowed:
        raise invalid("where", f"Only where: {label}: choose one of {', '.join(HOWS[h] for h in allowed)}.")
    if how not in VALUED:
        return ""
    if not value:
        raise invalid("where", f"Only where: {label} {HOWS[how]}: choose one.")
    rows = State.objects if key == STATE else Label.objects.filter(deleted_at__isnull=True)
    found = rows.filter(workspace=workspace, name__iexact=value).values_list("name", flat=True).first()
    if found is None:
        raise invalid("where", f'Only where: no project of the workspace has the {label.lower()} "{value}".')
    return found


def an_option(field, value):
    """The option of a choice field a condition names, as the field spells it."""
    labels = list(field.options.filter(retired_at__isnull=True).order_by("position").values_list("label", flat=True))
    for label in labels:
        if label.lower() == value.lower():
            return label
    raise invalid("where", f'Only where: "{field.label}" has no option "{value}". Its options: {", ".join(labels)}.')


def dated(field, how, value, workspace):
    """The rows of a date field that fall where a condition asks, counted in days from today where the workspace
    is: before today, from today up to so many days on, or after that."""
    today = workspace_today(workspace)
    last = today + datetime.timedelta(days=int(value) if how in DAYS and str(value).isdigit() else 0)
    column = COLUMNS[field.type]
    start, end = today, last + datetime.timedelta(days=1)  # the end is the first day after
    if field.type == "datetime":
        zone = zone_of(workspace)
        start, end = (datetime.datetime.combine(day, datetime.time.min, tzinfo=zone) for day in (start, end))
    asked = {
        "past": {f"{column}__lt": start},
        "not_past": {f"{column}__lt": start},  # these are left out: a work item with no date is not past it
        "within": {f"{column}__gte": start, f"{column}__lt": end},
        "beyond": {f"{column}__gte": end},
    }
    return held(field).filter(**asked[how])


def meeting(field, how, value, workspace):
    """The rows of a field that meet a condition's value."""
    if how in DATED:
        return dated(field, how, value, workspace)
    rows = held(field)
    if how == "contains":
        return rows.filter(value_text__icontains=value)
    if field.type == "choice":
        return rows.filter(value_option__label__iexact=value)
    if field.type == "checkbox":
        return rows.filter(value_bool=value == "yes")
    # A text is the same whatever its case, its spacing and a final full stop, as the bars group it (text_key).
    words = r"\s+".join(re.escape(word) for word in value.rstrip(". ").split())
    return rows.filter(value_text__iregex=r"^\s*" + words + r"[.\s]*$")


def on_plane(items, key, how, value):
    """The ids of the work items whose state has this name, or that have a label (of this name)."""
    if key == STATE:
        return items.filter(state__name__iexact=value).values("id")
    rows = IssueLabel.objects.filter(deleted_at__isnull=True, label__deleted_at__isnull=True)
    return (rows.filter(label__name__iexact=value) if how in VALUED else rows).values("issue_id")


def matching(items, workspace, where, match="all"):
    """Those of the work items that meet every condition, or with match "any", at least one of them."""
    asked, fields = [], named_many(workspace, [c["field"] for c in where if c["field"] not in PLANE_ASKED])
    for condition in where:
        key, how = condition["field"], condition["how"]
        if key in PLANE_ASKED:
            found = on_plane(items, key, how, condition["value"])
        else:
            field = fields.get(key)
            if field is None or (how in (*VALUED, *DATED) and how not in ASKED.get(field.type, ())):
                # A field that has gone: nothing meets it, "is not" included, but every work item has no value of it.
                asked.append(~Q(id__in=[]) if how == "none" else Q(id__in=[]))
                continue
            valued = how in (*VALUED, *DATED)
            rows = meeting(field, how, condition["value"], workspace) if valued else held(field)
            found = rows.values("issue_id")
        asked.append(~Q(id__in=found) if how in ("is_not", "not_past", "none") else Q(id__in=found))
    if not asked:
        return items
    return items.filter(reduce(operator.or_ if match == "any" else operator.and_, asked))
