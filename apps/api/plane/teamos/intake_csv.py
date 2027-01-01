# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""A table from a file, through a hook (ADR 0013): the rows of a CSV file become work items as any hook's records do.

A spreadsheet, or a database of another tool exported as CSV, is one more source. Its first row names the columns,
and each row after it is a record a hook's mapping reads, a column by its heading in braces ({Site name}).
Nothing is fetched and nothing is scheduled: an admin of the project chooses the file, a CSV or the zip another
tool exports it in (csv_of).

Two requests, both from a project's Hooks pages:

- A new table (TableSetup). The file alone answers with how it reads (reading): its columns, what each would fill,
  and the states its rows name; nothing is changed. The file with a plan makes what the plan needs and the project
  lacks: the states, the workspace's fields, a template holding them, and a hook whose mapping says where each
  column goes. They are made as a setup file's are (setup_file.Import, intake_hooks.add_hook): the same checks and
  the same audit trail, and the States, Templates and Hooks pages export them for another installation.
- Its rows (TableRows). The file, sent to a hook, is applied a part at a time (PART rows a request; "more" and
  "next" say where the next request starts), each row through the hook's mapping, its template's checks and its
  delivery log, as a delivery of several records is. The same file again, or a later export of the same table,
  goes to the same hook: with an external id (the columns a row is found again by) a row updates its work item.

A record of a row holds each column's cell as text, by its heading; {$row}, the row's number in the file (the
headings are row 1); and the cell read as a date (day_of), which a mapping's dates name: {$day.<heading>} is its
day, and {$time.<heading>} its day with its time of day when the cell gives one.
"""

import base64
import binascii
import csv
import datetime
import io
import re
import zipfile
from collections import Counter

from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from rest_framework import status
from rest_framework.response import Response

from . import intake_hooks, setup_file, widgets, work_item_templates
from .errors import TeamosError
from .field_values import zone_of
from .models import Field, WorkItemTemplate, WorkItemTemplateField
from .models.intake import DeliveryChannel, DeliveryResult, HookAdapter
from .views import WorkspaceEndpoint
from .work_items import project_of

MAX_FILE = 2 * 1024 * 1024  # bytes of the CSV: it comes as base64 in JSON, within Plane's own limit for a request
MAX_COLUMNS = 60
PART = 200  # rows one request applies
SAMPLES = 3  # values of a column the reading shows
MAX_VALUES = 30  # different values a column of states may hold, and the reading lists for a column
MAX_FOUND_BY = 3
HEADING_LIMIT = 100
ID_JOIN = " | "  # between the cells an external id is made of
# What a column fills besides the parts of a work item a mapping names: a field of the template, or nothing.
FIELD, NOTHING = "field", "nothing"
PARTS = {key: label for key, label in intake_hooks.TARGETS.items() if key != "external_id"}
DATES = ("start_date", "target_date", "created_at", "completed_at")
FIELD_TYPES = {"text": "Text", "number": "Number", "date": "Date"}
FIELD_KEY = re.compile(r"^[a-z][a-z0-9_]{0,39}$")
# Plane's own colours for the default state of each group (plane/db/models/state.py).
GROUP_COLORS = {
    "backlog": "#60646C",
    "unstarted": "#60646C",
    "started": "#F59E0B",
    "completed": "#46A758",
    "cancelled": "#9AA4BC",
}
# The words of a heading that say what its column holds, in the order they are tried: a "Due date" is a due date
# before it is a date.
HEADINGS = (
    ("name", ("name", "title", "subject", "task", "summary")),
    ("state", ("status", "state", "stage")),
    ("priority", ("priority",)),
    ("assignees", ("assignee", "assignees", "assigned", "owner")),
    ("description", ("description", "details", "notes")),
    ("target_date", ("due", "deadline", "target")),
    ("created_at", ("created",)),
    ("completed_at", ("completed", "closed", "finished")),
    ("start_date", ("start", "date", "when")),
)
# The words of a state's name that say which of Plane's groups it belongs to; any other name is not started yet.
GROUP_WORDS = (
    ("completed", ("done", "complete", "completed", "closed", "finished", "resolved", "delivered")),
    ("cancelled", ("cancelled", "canceled", "killed", "rejected", "dropped", "void")),
    ("started", ("progress", "doing", "started", "ongoing", "review", "active", "underway")),
    ("backlog", ("backlog", "idea", "ideas", "intake", "later", "someday")),
)
MONTHS = {
    name[:length]: number
    for number, name in enumerate(
        (
            "january",
            "february",
            "march",
            "april",
            "may",
            "june",
            "july",
            "august",
            "september",
            "october",
            "november",
            "december",
        ),
        1,
    )
    for length in (3, len(name))
} | {"sept": 9}
TIME = r"(?:,?[ T]+(?:at\s+)?(\d{1,2}):(\d{2})(?::\d{2})?\s*([AaPp])?\.?[Mm]?\.?)?"
ISO_DAY = re.compile(r"^\d{4}-\d{2}-\d{2}(?:[T ].*)?$")
MONTH_FIRST = re.compile(rf"^([A-Za-z]{{3,9}})\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?(?:,?\s+(\d{{4}}))?{TIME}$")
DAY_FIRST = re.compile(rf"^(\d{{1,2}})(?:st|nd|rd|th)?\s+([A-Za-z]{{3,9}})\.?(?:,?\s+(\d{{4}}))?{TIME}$")
NUMBERS = re.compile(rf"^(\d{{1,4}})[/.\-](\d{{1,2}})[/.\-](\d{{1,4}}){TIME}$")
WEEKDAY = re.compile(r"^[A-Za-z]{3,9},\s+")
NOTE = re.compile(r"\s*\([^()]*\)\s*$")
# A cell read as a date, in a row's record: its day, and its day with its time of day.
DAY, TIME_OF_DAY = "$day", "$time"


def refused(message, code="bad_file", status_code=400):
    return TeamosError(message, code=code, status=status_code)


# ---- reading a date -----------------------------------------------------------------------------------
def moment(year, month, day, hour, minute, half):
    """YYYY-MM-DD, with THH:MM when the cell gives a time, or None for a day that does not exist."""
    try:
        text = datetime.date(year, month, day).isoformat()
    except ValueError:
        return None
    if hour is None:
        return text
    hour, minute = int(hour), int(minute)
    if half:
        if not 1 <= hour <= 12:
            return None
        hour = hour % 12 + (12 if half.lower() == "p" else 0)
    if hour > 23 or minute > 59:
        return None
    return f"{text}T{hour:02d}:{minute:02d}"


def day_of(cell, year, day_first=True):
    """The cell as the date a mapping takes, or None when it is not one. It reads what spreadsheets and Notion
    write: 2026-12-23, December 23, 2026, 23 Dec 2026, 23/12/2026, each with a time or without; of a range
    (December 23, 2026 → December 25, 2026) its first day. A date with no year (Dec 23) is of `year`, the year the
    file was saved in. 03/04/2026 could be two days: day_first says which (day_first_of)."""
    text = NOTE.sub("", cell.split("→")[0]).strip()  # "… 10:00 AM (GMT+4)": the zone's name is no part of it
    text = WEEKDAY.sub("", text)
    if ISO_DAY.match(text):
        try:
            datetime.date.fromisoformat(text[:10])
        except ValueError:
            return None
        return text.replace(" ", "T", 1)
    found = MONTH_FIRST.match(text)
    if found:
        month, day, given = found.group(1), found.group(2), found.group(3)
    else:
        found = DAY_FIRST.match(text)
        if found:
            day, month, given = found.group(1), found.group(2), found.group(3)
    if found:
        number = MONTHS.get(month.lower())
        if number is None:
            return None
        return moment(int(given or year), number, int(day), *found.group(4, 5, 6))
    found = NUMBERS.match(text)
    if not found:
        return None
    a, b, c = found.group(1, 2, 3)
    if len(a) == 4:
        return moment(int(a), int(b), int(c), *found.group(4, 5, 6))
    if len(c) not in (2, 4) or len(a) > 2:
        return None
    given = int(c) + (2000 if len(c) == 2 else 0)
    first, second = (int(a), int(b)) if day_first else (int(b), int(a))
    # A date that can only be read one way is read that way, whatever its column says.
    return moment(given, second, first, *found.group(4, 5, 6)) or moment(given, first, second, *found.group(4, 5, 6))


def day_first_of(cells):
    """Whether a column's dates written in numbers put the day first: one of them settles it for all (23/12/2026
    can only be day first, 12/23/2026 only month first). When none does, the day is first."""
    for cell in cells:
        found = NUMBERS.match(cell.split("→")[0].strip())
        if found and len(found.group(1)) <= 2:
            if int(found.group(1)) > 12:
                return True
            if int(found.group(2)) > 12:
                return False
    return True


# ---- reading the file -----------------------------------------------------------------------------------
class Table:
    """A file's table: its title, its columns' headings, and its rows as (number in the file, {heading: cell})."""

    def __init__(self, file, title, columns, rows, year, size, zone):
        self.file, self.title, self.columns, self.rows, self.year, self.size = file, title, columns, rows, year, size
        self.zone = zone
        self.day_first = {
            column: day_first_of(cells[column] for _, cells in rows if cells[column]) for column in columns
        }

    def cells(self, column):
        return [cells[column] for _, cells in self.rows if cells[column]]

    def day(self, column, cell):
        return day_of(cell, self.year, self.day_first[column])

    def is_date(self, column):
        cells = self.cells(column)
        return bool(cells) and all(self.day(column, cell) for cell in cells)

    def only_day(self, read):
        """The day of a date read with its time: of a time that names its zone, the day in the workspace's."""
        if len(read) > 10:
            try:
                moment = parse_datetime(read[:-1] + "+00:00" if read.endswith(("Z", "z")) else read)
            except ValueError:
                moment = None
            if moment is not None and moment.tzinfo is not None:
                return moment.astimezone(self.zone).date().isoformat()
        return read[:10]

    def records(self):
        """The rows as a mapping reads them."""
        out = []
        for number, cells in self.rows:
            read = {column: self.day(column, cell) for column, cell in cells.items() if cell}
            out.append(
                {
                    **cells,
                    "$row": number,
                    # A cell that is no date is kept as it is: a date mapped from it refuses the row with what it said.
                    DAY: {column: self.only_day(found) if found else cells[column] for column, found in read.items()},
                    TIME_OF_DAY: {column: found or cells[column] for column, found in read.items()},
                }
            )
        return out


def title_of(name):
    """The table's name from its file's: no folder, no .csv, and not the id Notion ends an export's name with."""
    title = re.split(r"[/\\]", name)[-1]
    title = re.sub(r"\.(csv|zip|txt|tsv)$", "", title, flags=re.IGNORECASE)
    title = re.sub(r"_all$", "", title)
    title = re.sub(r"\s+[0-9a-f]{32}$", "", title)
    return " ".join(title.split()) or "Table"


def csv_of(name, raw):
    """(title, the CSV's bytes, the year it was saved in or None). A zip is what Notion exports a database as: its
    CSV is read, the one ending _all.csv (every property, not one view's) when it holds that too."""
    if raw[:4] != b"PK\x03\x04":
        return title_of(name), raw, None
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            found = [i for i in archive.infolist() if not i.is_dir() and i.filename.lower().endswith(".csv")]
            if not found:
                raise refused(f'"{name}" holds no CSV file: export the table as CSV.')
            chosen = next((i for i in found if i.filename.lower().endswith("_all.csv")), None)
            if chosen is None and len(found) > 1:
                raise refused(f'"{name}" holds {len(found)} CSV files: unzip it and choose the one to import.')
            chosen = chosen or found[0]
            with archive.open(chosen) as held:
                content = held.read(MAX_FILE + 1)
            return title_of(chosen.filename), content, chosen.date_time[0]
    except (zipfile.BadZipFile, NotImplementedError, RuntimeError, OSError):
        raise refused(f'"{name}" is a zip that cannot be read: unzip it and choose its CSV file.') from None


def text_of(name, raw):
    if len(raw) > MAX_FILE:
        raise refused(
            f'"{name}" is larger than {MAX_FILE // 1024 // 1024} MB: split the table into smaller files.',
            "too_large",
            413,
        )
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        try:
            return raw.decode("utf-16")
        except UnicodeDecodeError:
            raise refused(f'"{name}" could not be read as text: save it as CSV (UTF-8).') from None
    if b"\x00" in raw:
        raise refused(f'"{name}" is not a CSV file: export the table as CSV, not as a spreadsheet file.')
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("cp1252", errors="replace")  # what a spreadsheet on Windows saves a CSV as


def delimiter_of(text):
    """What divides the cells: the comma, or the semicolon or tab a spreadsheet writes where the comma is the
    decimal mark. Whichever the first row has most of, outside its quotes."""
    first = re.sub(r'"[^"]*"', "", text.split("\n", 1)[0])
    return max(",;\t", key=first.count)


def headings(row):
    """The columns' headings as a mapping names them: a full stop or a brace, which a mapping reads as its own, is
    a space; a column with no heading is "Column 3"; a heading used twice gets a number."""
    out = []
    for n, cell in enumerate(row, 1):
        name = " ".join(re.sub(r"[.{}]", " ", cell).split()).lstrip("$ ")[:HEADING_LIMIT].strip() or f"Column {n}"
        base, count = name, 2
        while name.lower() in {other.lower() for other in out}:
            name, count = f"{base} {count}", count + 1
        out.append(name)
    return out


def table_of(body, workspace):
    """The table of what the page sent: {"name": the file's name, "content": its bytes in base64, "saved": the day
    the file was last saved, which says what year a date without one is of}."""
    if not isinstance(body, dict):
        raise refused("Send the file as its name and its content.", "invalid")
    name = " ".join(str(body.get("name") or "").split())[:200] or "The file"
    try:
        raw = base64.b64decode(body.get("content") or "", validate=True)
    except (binascii.Error, ValueError, TypeError):
        raise refused(f'"{name}" did not arrive whole: choose the file again.') from None
    if not raw:
        raise refused(f'"{name}" is empty.')
    title, raw, year = csv_of(name, raw)
    text = text_of(name, raw)
    zone = zone_of(workspace)
    if year is None:
        saved = re.match(r"^(\d{4})-\d{2}-\d{2}", str(body.get("saved") or ""))
        year = int(saved.group(1)) if saved else timezone.now().astimezone(zone).year
    try:
        lines = list(csv.reader(io.StringIO(text, newline=""), delimiter=delimiter_of(text)))
    except csv.Error as problem:
        raise refused(f'"{name}" could not be read as CSV: {problem}.') from None
    blank = 0
    while lines and not any(cell.strip() for cell in lines[0]):
        lines.pop(0)  # blank lines before the headings
        blank += 1
    if not lines:
        raise refused(f'"{name}" has no rows.')
    width = max(len(line) for line in lines)
    if width > MAX_COLUMNS:
        raise refused(f'"{name}" has {width} columns: at most {MAX_COLUMNS}.')
    columns = headings(lines[0] + [""] * (width - len(lines[0])))
    rows = []
    for number, line in enumerate(lines[1:], blank + 2):
        cells = [cell.strip() for cell in line] + [""] * (width - len(line))
        if any(cells):
            rows.append((number, dict(zip(columns, cells, strict=True))))
    if not rows:
        raise refused(f'"{name}" has its headings and no rows under them.')
    return Table(name, title, columns, rows, year, len(raw), zone)


# ---- how a file reads -------------------------------------------------------------------------------------
def words_of(text):
    return set(re.findall(r"[a-z0-9]+", text.lower()))


def group_for(name):
    """The group a state of this name most likely belongs to."""
    words = words_of(name)
    return next((group for group, said in GROUP_WORDS if words & set(said)), "unstarted")


def key_for(heading, taken):
    """A field's key from a column's heading: lowercase letters, digits and underscores, starting with a letter."""
    key = re.sub(r"[^a-z0-9]+", "_", heading.lower()).strip("_")
    key = (key if re.match(r"[a-z]", key) else f"column_{key}".strip("_"))[:40].strip("_")
    base, count = key, 2
    while key in taken:
        key, count = f"{base[: 40 - len(str(count)) - 1]}_{count}", count + 1
    return key


def fits(part, cells, is_date):
    """Whether a column's cells can fill this part of a work item."""
    if part in DATES:
        return is_date
    if part == "state":
        return len({cell.lower() for cell in cells}) <= MAX_VALUES
    if part == "priority":
        return all(cell.lower() in intake_hooks.PRIORITIES for cell in cells)
    if part == "assignees":
        return bool(cells) and all("@" in piece for cell in cells for piece in re.split(r"[,;\s]+", cell) if piece)
    return True


def free_name(name, taken, limit):
    """The name, or the name with a number when the project has one of it already."""
    name = name[:limit].strip()
    out, count = name, 2
    while out.lower() in taken:
        out, count = f"{name[: limit - len(str(count)) - 3].strip()} ({count})", count + 1
    return out


def reading(project, table):
    """How the file reads, for the page to show before anything is made: each column with what it would fill, and
    what the plan may choose from."""
    states = {s.name.lower(): s for s in setup_file.states_of(project)}
    fields = list(Field.objects.filter(workspace=project.workspace, retired_at__isnull=True))
    by_key = {f.key: f for f in fields}
    by_label = {f.label.lower(): f for f in fields}
    columns, keys = [], set()
    for heading in table.columns:
        cells = table.cells(heading)
        values = Counter()
        spelled = {}
        for cell in cells:
            values[spelled.setdefault(cell.lower(), cell)] += 1
        is_date = table.is_date(heading)
        known = by_label.get(heading.lower()) or by_key.get(key_for(heading, set()))
        key = known.key if known else key_for(heading, keys | set(by_key))
        keys.add(key)
        samples = list(values)[:SAMPLES]
        columns.append(
            {
                "name": heading,
                "filled": len(cells),
                "samples": samples,
                "is_date": is_date,
                # A date as it will be kept, so a wrong year or a day read as a month is seen before the import.
                "read_as": [table.day(heading, sample) for sample in samples] if is_date else [],
                "values": [
                    {
                        "value": value,
                        "rows": rows,
                        "state": states[value.lower()].name if value.lower() in states else None,
                        "group": states[value.lower()].group if value.lower() in states else group_for(value),
                    }
                    for value, rows in values.items()
                ]
                if len(values) <= MAX_VALUES
                else None,
                "to": FIELD,
                "field": {
                    "key": key,
                    "label": known.label if known else heading,
                    "type": known.type if known else ("date" if is_date else "text"),
                    "known": known is not None,
                },
            }
        )
    # What each column most likely fills: by the words of its heading, and only when its cells fit.
    taken = set()
    for part, said in HEADINGS:
        for column in columns:
            if column["name"] in taken or not words_of(column["name"]) & set(said):
                continue
            if fits(part, table.cells(column["name"]), column["is_date"]):
                column["to"] = part
                taken.add(column["name"])
                break
    if not any(column["to"] == "name" for column in columns):
        first = next((column for column in columns if column["name"] not in taken), columns[0])
        first["to"] = "name"
    named = next(column for column in columns if column["to"] == "name")
    names = [cell.lower() for cell in table.cells(named["name"])]
    hooks = {name.lower() for name in intake_hooks.hooks_of(project).values_list("name", flat=True)}
    templates = {name.lower() for name in work_item_templates.templates_of(project).values_list("name", flat=True)}
    return {
        "file": table.file,
        "title": table.title,
        "rows": len(table.rows),
        "year": table.year,
        "columns": columns,
        # A row is found again by its name when no two rows share one: then the same file twice makes nothing twice.
        "found_by": [named["name"]] if len(set(names)) == len(names) else [],
        "names": {
            "hook": free_name(table.title, hooks, intake_hooks.NAME_LIMIT),
            "template": free_name(table.title, templates, work_item_templates.NAME_LIMIT),
        },
        "parts": [
            *({"key": key, "label": label} for key, label in PARTS.items()),
            {"key": FIELD, "label": "A field of the template"},
            {"key": NOTHING, "label": "Nothing: leave it out"},
        ],
        "field_types": [{"key": key, "label": label} for key, label in FIELD_TYPES.items()],
        "groups": list(widgets.GROUPS),
        "states": [{"name": s.name, "group": s.group} for s in states.values()],
        "part": PART,
    }


# ---- the plan: what to make of the file ---------------------------------------------------------------------
def invalid(message):
    return TeamosError(message, code="invalid", status=400, fields={"plan": message})


def a_plan_name(plan, key, what, limit):
    name = " ".join(str(plan.get(key) or "").split())
    if not name:
        raise invalid(f"Give {what} a name.")
    if len(name) > limit:
        raise invalid(f"{what[0].upper()}{what[1:]}'s name is longer than {limit} characters.")
    return name


def place(column, read=None):
    """Where a column's cell is in a row's record, for a mapping: {Heading}, or read as a date, {$day.Heading}."""
    return f"{{{read}.{column}}}" if read else f"{{{column}}}"


# How each part of a work item, and each type of field, reads a date: Plane's dates and a Date field keep a day.
READ_AS = {
    "start_date": DAY,
    "target_date": DAY,
    "created_at": TIME_OF_DAY,
    "completed_at": TIME_OF_DAY,
    "date": DAY,
    "datetime": TIME_OF_DAY,
}


def planned(project, table, plan):
    """The plan checked against the file: (hook name, template name, mapping, fields to make sure of, states to
    make sure of). Each refusal says what to change on the page."""
    if not isinstance(plan, dict):
        raise invalid("Send the plan as an object: where each column goes.")
    hook_name = a_plan_name(plan, "hook", "the hook", intake_hooks.NAME_LIMIT)
    template_name = a_plan_name(plan, "template", "the template", work_item_templates.NAME_LIMIT)
    known = {f.key: f for f in Field.objects.filter(workspace=project.workspace, retired_at__isnull=True)}
    labels = {f.label.lower(): f for f in known.values()}
    mapping, fields, used, state_column = {"fields": {}}, [], set(), None
    for entry in plan.get("columns") or []:
        column = entry.get("name") if isinstance(entry, dict) else None
        if column not in table.columns:
            raise invalid(f'The file has no column "{column}". Its columns are: {", ".join(table.columns)}.')
        if column in used:
            raise invalid(f'The column "{column}" is in the plan twice.')
        used.add(column)
        to = entry.get("to")
        if to == NOTHING:
            continue
        if to in PARTS:
            if to in mapping:
                raise invalid(f'Two columns fill the {PARTS[to].lower()}: "{column}" is the second. Choose one.')
            if to == "state":
                state_column = column
            mapping[to] = place(column, READ_AS.get(to))
            continue
        if to != FIELD:
            raise invalid(f'The column "{column}": choose what it fills.')
        key, label = str(entry.get("key") or ""), " ".join(str(entry.get("label") or "").split())
        field = known.get(key) or labels.get(label.lower())
        if field is None:
            kind = entry.get("type") or "text"
            if not FIELD_KEY.match(key):
                raise invalid(
                    f'The column "{column}": a field\'s key starts with a lowercase letter and holds only lowercase '
                    f'letters, digits and underscores, at most 40; "{key}" does not.'
                )
            if not label:
                raise invalid(f'The column "{column}": give its field a label.')
            if kind not in FIELD_TYPES:
                raise invalid(f'The column "{column}": a new field is {", ".join(FIELD_TYPES.values())}.')
        else:
            key, label, kind = field.key, field.label, field.type
        if key in mapping["fields"]:
            raise invalid(f'Two columns fill the field "{key}": "{column}" is the second. Give it another key.')
        mapping["fields"][key] = place(column, READ_AS.get(kind))
        fields.append({"key": key, "label": label, "type": kind, "help_text": None, "options": []})
    if "name" not in mapping:
        raise invalid("Choose the column that holds each row's name: a work item needs one.")
    # The columns a row is found again by make its external id: the same row in a later file updates its work item.
    found_by = plan.get("found_by") or []
    if not isinstance(found_by, list) or any(column not in table.columns for column in found_by):
        raise invalid(f"A row is found again by columns of the file: {', '.join(table.columns)}.")
    if len(found_by) > MAX_FOUND_BY:
        raise invalid(f"A row is found again by at most {MAX_FOUND_BY} columns.")
    if found_by:
        # A date is kept as it is read, so the same day written another way in a later file is the same row.
        mapping["external_id"] = ID_JOIN.join(
            place(column, DAY if table.is_date(column) else None) for column in found_by
        )
        seen = {}
        for record in table.records():
            said = intake_hooks.render(mapping["external_id"], record)
            if not said:
                continue  # a row with none of it: it is made anew at each import
            if said.lower() in seen:
                first, what = seen[said.lower()], " and ".join(found_by)
                raise invalid(
                    f'Rows {first} and {record["$row"]} have the same {what} ("{said}"): found again by it, they '
                    "would be one work item. Choose columns that tell every row apart, or none."
                )
            seen[said.lower()] = record["$row"]
    if not mapping["fields"]:
        del mapping["fields"]
    states = []
    if state_column is not None:
        have = {s.name.lower() for s in setup_file.states_of(project)}
        groups = {
            str(s.get("name") or "").lower(): s.get("group") for s in plan.get("states") or [] if isinstance(s, dict)
        }
        values = dict.fromkeys(cell.lower() for cell in table.cells(state_column))
        spelled = {cell.lower(): cell for cell in reversed(table.cells(state_column))}
        if len(values) > MAX_VALUES:
            raise invalid(
                f'The column "{state_column}" has {len(values)} different values: too many to be the states of a '
                "project. Send it to a field instead."
            )
        for value in values:
            if value in have:
                continue
            group = groups.get(value) or group_for(value)
            if group not in widgets.GROUPS:
                raise invalid(f'The state "{spelled[value]}": its group is one of {", ".join(widgets.GROUPS)}.')
            states.append({"name": spelled[value], "group": group, "color": GROUP_COLORS[group]})
    return hook_name, template_name, mapping, fields, states


def set_up(request, access, project, table, plan):
    """Make what the plan needs and the project lacks, all of it or none: the states, the fields, the template,
    and the hook. {hook, made, already}."""
    hook_name, template_name, mapping, fields, states = planned(project, table, plan)
    keys = [field["key"] for field in fields]
    with transaction.atomic():
        template = WorkItemTemplate.objects.filter(
            project=project, name__iexact=template_name, deleted_at__isnull=True
        ).first()
        if template is not None:
            has = set(WorkItemTemplateField.objects.filter(template=template).values_list("field__key", flat=True))
            lacks = [key for key in keys if key not in has]
            if lacks:
                raise invalid(
                    f'The {project.name} project already has a template "{template.name}", without the '
                    f"field{'s' if len(lacks) > 1 else ''} {', '.join(lacks)}: give this table's template another "
                    "name, or add them to that one on the Templates page."
                )
        document = setup_file.a_file(
            states=[{"project": project.identifier, **state} for state in states],
            fields=fields,
            templates=[
                {
                    "project": project.identifier,
                    "name": template_name,
                    "about": f'The columns of the table "{table.title}".'[: work_item_templates.ABOUT_LIMIT],
                    "fields": [{"key": key, "required": False} for key in keys],
                }
            ],
        )
        result = setup_file.Import(access, document, into=project).run(("states", "fields", "templates"))
        if result["notes"]:
            # Something the rows need was left out: nothing is made, and the reason is the one a setup file gets.
            raise TeamosError(" ".join(result["notes"]), code="not_set_up", status=409)
        template = WorkItemTemplate.objects.get(project=project, name__iexact=template_name, deleted_at__isnull=True)
        added = intake_hooks.add_hook(
            request,
            access,
            project.id,
            {
                "name": hook_name,
                "about": f'The rows of the table "{table.title}", imported from a file.'[: intake_hooks.ABOUT_LIMIT],
                "template_id": str(template.id),
                "mapping": mapping,
            },
        )
    # Its secret is not shown: a file needs none. An admin makes a new one if another system is to send to it.
    return {
        "hook": added["hook"],
        "made": {**result["made"], "hooks": 1},
        "already": {**result["already"], "hooks": 0},
    }


# ---- the rows ---------------------------------------------------------------------------------------------
def columns_read(pattern):
    """The file's columns a mapping's pattern names: {Heading} and {$day.Heading}, not {$now} and the like."""
    out = []
    for path in (path.strip() for path in intake_hooks.PLACEHOLDER.findall(pattern or "")):
        read = next((word for word in (DAY, TIME_OF_DAY) if path.startswith(f"{word}.")), None)
        if read:
            out.append(path[len(read) + 1 :])
        elif not path.startswith("$"):
            out.append(path)
    return out


def import_rows(access, project_id, hook_id, body):
    """Apply one part of the file's rows through the hook: {rows, start, next, more, counts, refused}."""
    project = project_of(access, project_id)
    intake_hooks.require_admin(access, project)
    hook = intake_hooks.hook_of(project, hook_id)
    if hook.paused:
        raise TeamosError(
            f'The hook "{hook.name}" is paused: turn it back on to import a file.', code="paused", status=409
        )
    if hook.adapter != HookAdapter.JSON:
        raise TeamosError(
            f"The hook \"{hook.name}\" reads Notion's pages, not a file's rows: import the file as a new table, "
            "which makes a hook of its own.",
            code="not_a_table",
            status=409,
        )
    table = table_of(body, project.workspace)
    lacks = [column for column in columns_read(hook.mapping.get("name")) if column not in table.columns]
    if lacks:
        raise refused(
            f'"{table.file}" has no column "{lacks[0]}", where the hook "{hook.name}" reads each row\'s name. '
            f"Its columns are: {', '.join(table.columns)}. If this is another table, import it as a new one.",
            "not_this_table",
            409,
        )
    start = body.get("start", 0)
    if isinstance(start, bool) or not isinstance(start, int) or not 0 <= start <= len(table.rows):
        raise refused(f"Start: a row of the file, from 0 to {len(table.rows)}.", "invalid")
    records = table.records()[start : start + PART]
    with transaction.atomic():
        context = intake_hooks.context_of(hook)
        outcomes = intake_hooks.apply_records(hook, context, records, DeliveryChannel.PUSH)
        if outcomes:
            sender = f"file: {table.file}"[:100]
            intake_hooks.log_rows(hook, outcomes, DeliveryChannel.PUSH, sender=sender, size=table.size)
    counts = intake_hooks.counts_of(outcomes)
    following = start + len(records)
    if records:
        access.record(
            "project",
            "hook_file_imported",
            "intake_hook",
            hook.id,
            f'Imported rows {records[0]["$row"]} to {records[-1]["$row"]} of "{table.file}" into the hook '
            f'"{hook.name}" of the {project.name} project: '
            + (", ".join(f"{n} {key}" for key, n in counts.items() if n) or "nothing"),
        )
    return {
        "rows": len(table.rows),
        "start": start,
        "next": following,
        "more": following < len(table.rows),
        "counts": counts,
        "refused": [
            {"row": record["$row"], "reason": outcome.reason}
            for record, outcome in zip(records, outcomes, strict=True)
            if outcome.result == DeliveryResult.REFUSED
        ],
    }


class TableSetup(WorkspaceEndpoint):
    """POST …/projects/<project_id>/hooks/csv/: {"name", "content", "saved"} alone answers with how the file
    reads; with "plan" it makes the states, fields, template and hook the plan needs. No row is applied here."""

    def post(self, request, slug, project_id):
        project = project_of(self.access, project_id)
        intake_hooks.require_admin(self.access, project)
        body = request.data if isinstance(request.data, dict) else {}
        table = table_of(body, project.workspace)
        if body.get("plan") is None:
            return Response(reading(project, table), status=status.HTTP_200_OK)
        return Response(set_up(request, self.access, project, table, body["plan"]), status=status.HTTP_201_CREATED)


class TableRows(WorkspaceEndpoint):
    """POST …/projects/<project_id>/hooks/<id>/csv/: {"name", "content", "saved", "start"} applies the file's rows
    from "start", PART of them; "more" and "next" in the answer say where the next request goes on."""

    def post(self, request, slug, project_id, hook_id):
        body = request.data if isinstance(request.data, dict) else {}
        return Response(import_rows(self.access, project_id, hook_id, body), status=status.HTTP_200_OK)
