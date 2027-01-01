# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""An individual goal marked from work items (ADR 0032): the measure, and what it counts for each person.

A measure belongs to one project and says, in that project's own terms:

    who       whom a work item counts for: its assignees, a field of the project that names the person (a
              person field, or a text holding emails or names, matched to the org chart), or everyone who has
              the goal (a figure of the whole team, the same for each of them)
    where     which work items count: conditions on the state group, a label, a module or a field
    dated     the date that puts a work item in a quarter: due, completed, created, or a date field
    figure    what is counted: the number of work items, the percent completed, the percent completed by the
              due date, the percent matching a condition, the average of a number field, or the average hours or minutes
              between two date-time fields
    met       the figure the goal is met at, at least or at most (direction); exceeded, optional, likewise

Cancelled work items are never counted. A figure counts every matching work item whoever is looking: it is a
score, not a list. Nothing here names a company, a project or a field: they are the workspace's own.
"""

import datetime
import re
from decimal import Decimal

from django.db.models import Exists, OuterRef, Q
from django.utils.functional import cached_property

from .field_values import zone_of
from .models import Field, FieldValue, WorkItemTemplateField
from .models.kpis import EXCEEDED, MET, NOT_MET
from .permissions import workspace_today
from .plane import Issue, IssueAssignee, IssueLabel, Label, Module, ModuleIssue
from .structure import invalid

STATE_GROUPS = {
    "backlog": "Backlog",
    "unstarted": "Not started",
    "started": "In progress",
    "completed": "Completed",
}
FIGURES = {
    "count": "Number of work items",
    "completed": "Percent completed",
    "on_time": "Percent completed by the due date",
    "matching": "Percent matching a condition",
    "average": "Average of a number field",
    "hours": "Average hours between two date-times",
    "minutes": "Average minutes between two date-times",
}
# A time between two date-times: (the seconds in one of its unit, the unit as it is written after a figure).
TIMES = {"hours": (3600, " h"), "minutes": (60, " min")}
DATES = {"due": "Due date", "completed": "Completed date", "created": "Created date"}
DIRECTIONS = {"at_least": "at least", "at_most": "at most"}
HOWS = {"is": "is", "contains": "contains"}
MAX_CONDITIONS = 5
PERCENTS = ("completed", "on_time", "matching")
ON_TIME_WORDS = {
    "on_time": "Completed on time",
    "late": "Completed after the due date",
    "overdue": "Overdue: not completed",
    "not_due": "Not due yet: left out",
}
PIECES = re.compile(r"[,;/&\n]|\band\b", re.IGNORECASE)


# ---- the fields of a project ---------------------------------------------------------------------------
def fields_by_key(project):
    """{key: field} of the fields the project's templates ask for, and of those its work items carry."""
    used = WorkItemTemplateField.objects.filter(template__project=project).values_list("field_id", flat=True)
    carried = FieldValue.objects.filter(issue__project=project).values_list("field_id", flat=True).distinct()
    rows = Field.objects.filter(workspace_id=project.workspace_id, id__in=set(used) | set(carried))
    return {field.key: field for field in rows}


def choices(project):
    """What the measure's dialog offers for a project: its fields, labels, modules and the words of each choice."""
    fields = sorted(fields_by_key(project).values(), key=lambda f: f.label.lower())
    options = {}
    for field in fields:
        if field.type == "choice":
            options[field.key] = [o.label for o in field.options.filter(retired_at__isnull=True).order_by("position")]
    labels = Label.objects.filter(project=project).order_by("name").values_list("name", flat=True)
    modules = Module.objects.filter(project=project, archived_at__isnull=True).order_by("name")
    return {
        "fields": [{"key": f.key, "label": f.label, "type": f.type, "options": options.get(f.key, [])} for f in fields],
        "labels": list(labels),
        "modules": list(modules.values_list("name", flat=True)),
        "state_groups": STATE_GROUPS,
        "figures": FIGURES,
        "dates": DATES,
        "directions": DIRECTIONS,
    }


# ---- reading a measure from a request ----------------------------------------------------------------------
def field_key(raw, fields, what, types=None):
    """The key in "field:<key>", of a field of the project (of one of types, when given)."""
    key = raw[6:] if isinstance(raw, str) and raw.startswith("field:") else None
    field = fields.get(key)
    if field is None:
        raise invalid("measure", f"{what}: choose a field of this project.")
    if types and field.type not in types:
        raise invalid("measure", f'{what}: "{field.label}" is not {types[-1]} field.')
    return key


def condition_in(raw, fields, what):
    if not isinstance(raw, dict):
        raise invalid("measure", f"{what} must be an object with on, how and value.")
    on, how, value = raw.get("on"), raw.get("how") or "is", raw.get("value")
    if how not in HOWS:
        raise invalid("measure", f"{what}: is, or contains.")
    if not isinstance(value, str) or not value.strip() or len(value) > 255:
        raise invalid("measure", f"{what}: give the value to look for.")
    value = value.strip()
    if on == "state":
        if value not in STATE_GROUPS:
            raise invalid("measure", f"{what}: a state is one of {', '.join(STATE_GROUPS.values())}.")
        how = "is"
    elif on not in ("label", "module"):
        on = "field:" + field_key(on, fields, what)
    return {"on": on, "how": how, "value": value}


def number_in(raw, what, required=True):
    if raw in (None, ""):
        if required:
            raise invalid("measure", f"{what}: give a number.")
        return None
    if isinstance(raw, bool) or not isinstance(raw, int | float) or not 0 <= raw <= 1_000_000:
        raise invalid("measure", f"{what}: a number from 0.")
    return raw


def clean(project, raw):
    """A measure as it is stored, checked against the project's fields; raises the reason it is refused."""
    if not isinstance(raw, dict):
        raise invalid("measure", "measure: an object saying what is counted, or nothing for a goal marked by hand.")
    fields = fields_by_key(project)
    who = raw.get("who") or "assignee"
    if who not in ("assignee", EVERYONE):
        who = "field:" + field_key(who, fields, "Counts for", ("text", "person", "a text or person"))
    where = raw.get("where") or []
    if not isinstance(where, list) or len(where) > MAX_CONDITIONS:
        raise invalid("measure", f"Only work items where: up to {MAX_CONDITIONS} conditions.")
    dated = raw.get("dated") or "due"
    if dated not in DATES:
        dated = "field:" + field_key(dated, fields, "Dated by", ("date", "datetime", "a date"))
    figure = raw.get("figure")
    if figure not in FIGURES:
        raise invalid("measure", "Measure: choose what is counted.")
    direction = raw.get("direction") or "at_least"
    if direction not in DIRECTIONS:
        raise invalid("measure", "Met at: at least, or at most.")
    met = number_in(raw.get("met"), "Met at")
    exceeded = number_in(raw.get("exceeded"), "Exceeded at", required=False)
    if figure in PERCENTS and (met > 100 or (exceeded or 0) > 100):
        raise invalid("measure", "A percent is from 0 to 100.")
    if exceeded is not None and (exceeded < met if direction == "at_least" else exceeded > met):
        better = "more" if direction == "at_least" else "less"
        raise invalid("measure", f"Exceeded at: {better} than what the goal is met at, or the same.")
    out = {
        "who": who,
        "where": [condition_in(row, fields, f"Condition {n}") for n, row in enumerate(where, 1)],
        "dated": dated,
        "figure": figure,
        "direction": direction,
        "met": met,
        "exceeded": exceeded,
    }
    if figure == "matching":
        out["match"] = condition_in(raw.get("match"), fields, "Matching")
    if figure == "average":
        out["field"] = field_key(f"field:{raw.get('field')}", fields, "Average of", ("number", "a number"))
    if figure in TIMES:
        for end in ("start", "end"):
            out[end] = field_key(
                f"field:{raw.get(end)}", fields, "From" if end == "start" else "To", ("datetime", "a date and time")
            )
    return out


def words(kpi):
    """A measure in a line: "Claims · percent completed by the due date · met at 90"."""
    measure, project = kpi.measure, kpi.project
    if not measure:
        return "By hand"
    if project is None or project.deleted_at is not None:
        return "Its project was removed: edit this goal and choose again."
    unit = "%" if measure["figure"] in PERCENTS else TIMES.get(measure["figure"], (0, ""))[1]
    said = f"{project.name} · {FIGURES[measure['figure']].lower()} · met at {DIRECTIONS[measure['direction']]} "
    said += f"{measure['met']:g}{unit}"
    if measure.get("exceeded") is not None:
        said += f", exceeded at {measure['exceeded']:g}{unit}"
    return said


EVERYONE = "everyone"  # who: every work item counts for everyone who has the goal


# ---- counting ------------------------------------------------------------------------------------------------
def quarter_days(year, quarter):
    first = datetime.date(year, 3 * quarter - 2, 1)
    after = datetime.date(year + 1, 1, 1) if quarter == 4 else datetime.date(year, 3 * quarter + 1, 1)
    return first, after - datetime.timedelta(days=1)


def value_of(row):
    """A field value as the thing to compare: text, a number, a date, a moment, a choice's label, a user id."""
    for column in ("value_text", "value_number", "value_date", "value_datetime", "value_bool", "value_user_id"):
        if row[column] not in (None, ""):
            return row[column]
    return row["value_option__label"]


def said(value):
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, Decimal):
        return f"{value.normalize():f}"
    return str(value)


class Matcher:
    """Who a piece of text names in the org chart: by email, by full name, or by a first name only one has."""

    def __init__(self, rolemap):
        self.rolemap = rolemap
        self.by_user, self.by_email, self.by_name, firsts = {}, {}, {}, {}
        for person in rolemap.active.values():
            if person.get("user_id"):
                self.by_user[person["user_id"]] = person["id"]
            if person.get("email"):
                self.by_email[person["email"].strip().lower()] = person["id"]
            name = " ".join((person["full_name"] or "").lower().split())
            if name:
                self.by_name.setdefault(name, []).append(person["id"])
                firsts.setdefault(name.split()[0], []).append(person["id"])
        self.by_first = {first: ids[0] for first, ids in firsts.items() if len(ids) == 1}

    def people(self, text):
        """(the people a text names, whether a piece of it named nobody)."""
        found, missed = [], False
        for piece in PIECES.split(text):
            piece = " ".join(piece.lower().split())
            if not piece:
                continue
            named = self.by_name.get(piece, [])
            person = self.by_email.get(piece) or (named[0] if len(named) == 1 else None)
            person = person or self.by_first.get(piece.split()[0])
            if person is None:
                missed = True
            elif person not in found:
                found.append(person)
        return found, missed


class WorkItems:
    """The work items of a project in one quarter, by the date that puts them there, and what the measures counted on
    them read: each kind of it once, when the first measure asks, so the goals of one project share it."""

    def __init__(self, project, dated, year, quarter):
        first, last = quarter_days(year, quarter)
        found = Issue.issue_objects.filter(project=project).exclude(state__group="cancelled")
        # Only the quarter's work items are read. A day either side is read too for a moment, since the quarter is
        # the workspace's and the moment is kept in UTC; Counting keeps the exact days.
        day = datetime.timedelta(days=1)
        near = (first - day, last + day)
        if dated == "due":
            found = found.filter(target_date__range=(first, last))
        elif dated in ("completed", "created"):
            found = found.filter(**{f"{dated}_at__date__range": near})
        else:
            on = FieldValue.objects.filter(issue_id=OuterRef("pk"), field__key=dated[6:])
            on = on.filter(Q(value_date__range=(first, last)) | Q(value_datetime__date__range=near))
            found = found.filter(Exists(on))
        self.rows = list(
            found.values(
                "id", "name", "sequence_id", "state__group", "state__name", "target_date", "completed_at", "created_at"
            )
        )
        self.ids = found.values("id")  # a subquery, not a list of every id
        self.values, self.read = {}, set()

    def values_of(self, keys):
        """{work item id: {field key: its value}}, of these fields at least."""
        missing = keys - self.read
        if missing:
            self.read |= missing
            for value in FieldValue.objects.filter(issue_id__in=self.ids, field__key__in=missing).values(
                "issue_id",
                "field__key",
                "value_text",
                "value_number",
                "value_date",
                "value_datetime",
                "value_bool",
                "value_user_id",
                "value_option__label",
            ):
                self.values.setdefault(value["issue_id"], {})[value["field__key"]] = value_of(value)
        return self.values

    def names_in(self, model, name):
        out = {}
        for issue_id, text in model.objects.filter(issue_id__in=self.ids, deleted_at__isnull=True).values_list(
            "issue_id", name
        ):
            out.setdefault(issue_id, []).append(text.lower())
        return out

    @cached_property
    def labels(self):
        return self.names_in(IssueLabel, "label__name")

    @cached_property
    def modules(self):
        return self.names_in(ModuleIssue, "module__name")

    @cached_property
    def assignees(self):
        out = {}
        for issue_id, user_id in IssueAssignee.objects.filter(
            issue_id__in=self.ids, deleted_at__isnull=True
        ).values_list("issue_id", "assignee_id"):
            out.setdefault(issue_id, []).append(user_id)
        return out


class Counting:
    """The work items of a goal's project in one quarter, by the person each counts for. work_items: those already
    read for another goal of the same project, date and quarter."""

    def __init__(self, workspace, rolemap, project, measure, year, quarter, work_items=None):
        self.measure, self.zone, self.today = measure, zone_of(workspace), workspace_today(workspace)
        first, last = quarter_days(year, quarter)
        items = work_items or WorkItems(project, measure["dated"], year, quarter)
        asked = {c["on"] for c in self.conditions()}
        self.values = items.values_of(self.keys())
        self.labels = items.labels if "label" in asked else {}
        self.modules = items.modules if "module" in asked else {}
        self.assignees = items.assignees if measure["who"] == "assignee" else {}
        matcher = Matcher(rolemap)
        self.by_person, self.unmatched, self.counted = {}, 0, 0
        self.team = [] if measure["who"] == EVERYONE else None  # the work items of a goal counted for everyone
        for row in items.rows:
            day = self.day(row)
            if day is None or not first <= day <= last:
                continue
            if not all(self.holds(row, condition) for condition in measure["where"]):
                continue
            self.counted += 1
            if self.team is not None:
                self.team.append(row)
                continue
            people, missed = self.people(row, matcher)
            if missed or not people:
                self.unmatched += 1
            for person in people:
                self.by_person.setdefault(person, []).append(row)

    def conditions(self):
        match = self.measure.get("match")
        return [*self.measure["where"], *([match] if match else [])]

    def keys(self):
        """The keys of the fields the measure reads."""
        measure = self.measure
        named = [measure["who"], measure["dated"], *(c["on"] for c in self.conditions())]
        keys = {name[6:] for name in named if name.startswith("field:")}
        return keys | {measure[k] for k in ("field", "start", "end") if measure.get(k)}

    def local(self, moment):
        return moment.astimezone(self.zone).date() if isinstance(moment, datetime.datetime) else moment

    def day(self, row):
        dated = self.measure["dated"]
        if dated == "due":
            return row["target_date"]
        if dated == "completed":
            return self.local(row["completed_at"])
        if dated == "created":
            return self.local(row["created_at"])
        value = self.values.get(row["id"], {}).get(dated[6:])
        return self.local(value) if isinstance(value, datetime.date) else None

    def holds(self, row, condition):
        on, value = condition["on"], condition["value"].lower()
        if on == "state":
            return row["state__group"] == condition["value"]
        if on == "label":
            have = self.labels.get(row["id"], [])
        elif on == "module":
            have = self.modules.get(row["id"], [])
        else:
            found = self.values.get(row["id"], {}).get(on[6:])
            have = [] if found is None else [said(found).lower()]
        if condition["how"] == "contains":
            return any(value in text for text in have)
        return value in have

    def people(self, row, matcher):
        who = self.measure["who"]
        if who == "assignee":
            users = self.assignees.get(row["id"], [])
            found = [matcher.by_user[u] for u in users if u in matcher.by_user]
            return list(dict.fromkeys(found)), len(found) < len(users)
        value = self.values.get(row["id"], {}).get(who[6:])
        if value is None:
            return [], False
        if not isinstance(value, str):  # a person field holds a login
            return ([matcher.by_user[value]], False) if value in matcher.by_user else ([], True)
        return matcher.people(value)

    def timing(self, row):
        """Where a work item stands against its due date: on_time (completed by it), late (completed after it),
        overdue (not completed, and the date has passed) or not_due (not completed, and the date has not passed
        or there is none). A work item that is not due yet is left out: it is neither on time nor late."""
        due = row["target_date"]
        if row["state__group"] != "completed":
            return "overdue" if due is not None and due < self.today else "not_due"
        done = self.local(row["completed_at"])
        return "on_time" if due is None or done is None or done <= due else "late"

    def figure(self, rows):
        """(the figure, how it reads) of one person's work items; (None, …) with nothing to count."""
        measure, figure = self.measure, self.measure["figure"]
        if not rows:
            return None, "Nothing to count"
        if figure == "count":
            return len(rows), f"{len(rows)} work item{'' if len(rows) == 1 else 's'}"
        if figure in PERCENTS:
            if figure == "completed":
                hits = sum(1 for row in rows if row["state__group"] == "completed")
            elif figure == "on_time":
                rows = [row for row in rows if self.timing(row) != "not_due"]
                if not rows:
                    return None, "Nothing due yet"
                hits = sum(1 for row in rows if self.timing(row) == "on_time")
            else:
                hits = sum(1 for row in rows if self.holds(row, measure["match"]))
            value = round(100 * hits / len(rows), 1)
            return value, f"{hits} of {len(rows)} · {value:g}%"
        numbers = []
        for row in rows:
            have = self.values.get(row["id"], {})
            if figure == "average":
                value = have.get(measure["field"])
                if isinstance(value, Decimal):
                    numbers.append(float(value))
            else:
                start, end = have.get(measure["start"]), have.get(measure["end"])
                if isinstance(start, datetime.datetime) and isinstance(end, datetime.datetime) and end >= start:
                    numbers.append((end - start).total_seconds() / TIMES[figure][0])
        if not numbers:
            return None, "Nothing to count"
        value = round(sum(numbers) / len(numbers), 2)
        unit = TIMES.get(figure, (0, ""))[1]
        return value, f"{value:g}{unit} on average over {len(numbers)}"

    def mark(self, value):
        if value is None:
            return None
        measure = self.measure
        met, exceeded = measure["met"], measure.get("exceeded")
        if measure["direction"] == "at_least":
            return EXCEEDED if exceeded is not None and value >= exceeded else MET if value >= met else NOT_MET
        return EXCEEDED if exceeded is not None and value <= exceeded else MET if value <= met else NOT_MET

    def rows_of(self, person_id):
        """The work items that count for a person: their own, or the whole team's where it counts for everyone."""
        return self.by_person.get(person_id, []) if self.team is None else self.team

    def result(self, person_id):
        value, text = self.figure(self.rows_of(person_id))
        return {"value": value, "figure": text, "mark": self.mark(value)}

    def why(self, row):
        """Why a work item does or does not count, in words; "" where every work item counts alike."""
        figure = self.measure["figure"]
        if figure == "on_time":
            return ON_TIME_WORDS[self.timing(row)]
        if figure == "completed":
            return "Completed" if row["state__group"] == "completed" else "Not completed"
        if figure == "matching":
            return "Matches" if self.holds(row, self.measure["match"]) else "Does not match"
        return ""

    def work_items(self, person_id, project):
        """The person's work items behind the figure, the latest first, each with why it counts or does not.
        counts: None where it is left out of the figure (not due yet) or every work item counts alike."""
        measure = self.measure
        rows = sorted(self.rows_of(person_id), key=lambda row: -row["sequence_id"])
        return [
            {
                "id": row["id"],
                "key": f"{project.identifier}-{row['sequence_id']}",
                "name": row["name"],
                "state": row["state__name"],
                "due": row["target_date"],
                "completed": self.local(row["completed_at"]) if row["state__group"] == "completed" else None,
                "counts": (
                    row["state__group"] == "completed"
                    if measure["figure"] == "completed"
                    else {"on_time": True, "not_due": None}.get(self.timing(row), False)
                    if measure["figure"] == "on_time"
                    else self.holds(row, measure["match"])
                    if measure["figure"] == "matching"
                    else None
                ),
                "why": self.why(row),
            }
            for row in rows
        ]


def counting(workspace, rolemap, kpi, year, quarter, shared=None):
    """The counting of a measured goal in a quarter, or None when it is marked by hand or its project is gone.
    shared: {(project id, dated): WorkItems} of the goals counted before it in this quarter, which it adds to."""
    project = kpi.project
    if not kpi.measure or project is None or project.archived_at is not None or project.deleted_at is not None:
        return None
    shared, key = {} if shared is None else shared, (project.id, kpi.measure["dated"])
    if key not in shared:
        shared[key] = WorkItems(project, kpi.measure["dated"], year, quarter)
    return Counting(workspace, rolemap, project, kpi.measure, year, quarter, shared[key])
