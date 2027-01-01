# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""A workspace's own settings: the company's limits and words, one teamos_setting row per key, each
change written to the audit trail.

A key with no row has its default, as has a stored value that no longer passes its checks. Most are a number or a
word; the industry is one of INDUSTRIES (or none), and the working week is the days and the hours the company works.
Reading is for every member; changing them is for an admin of the workspace or a role that may manage the company
set-up.
Each change writes one audit row (area "settings") with the values before and after.
"""

import copy
from dataclasses import dataclass
from datetime import time

from django.db import connection, transaction

from . import audit
from .errors import TeamosError
from .models import Setting

# The advisory lock of a change, with the workspace id (hashtext) as its second key: two changes at the
# same moment take turns, so each audit row has the values it really changed from.
CHANGE_LOCK = 7_770_102


# The industries a workspace picks from: broad sectors any company fits, Other for the rest. "" is none picked.
INDUSTRIES = (
    "Accounting",
    "Advertising and marketing",
    "Agriculture",
    "Automotive",
    "Banking and finance",
    "Construction",
    "Consulting",
    "Education",
    "Energy and utilities",
    "Engineering",
    "Government and public sector",
    "Healthcare",
    "Hospitality and tourism",
    "Insurance",
    "Legal services",
    "Logistics and transport",
    "Manufacturing",
    "Media and entertainment",
    "Non-profit",
    "Pharmaceuticals",
    "Real estate",
    "Retail and e-commerce",
    "Technology and software",
    "Telecommunications",
    "Other",
)

# The days of the week as the working week stores them, Monday first (Python's weekday() is the index).
DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
DAY_NAMES = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


@dataclass(frozen=True)
class Definition:
    default: object
    kind: str  # "int", "text", "choice" (one of choices, or "") or "week" (days, start and end)
    low: int  # for "text": the shortest length
    high: int  # for "text": the longest length
    label: str
    help: str
    # Set: only an admin of the workspace changes it, and this is why (the refusal, for anyone else).
    admin_only: str | None = None
    # And only the super user (the instance admin), not any admin: admin_only is the reason.
    super_user_only: bool = False
    choices: tuple = ()  # for "choice": (value, label) pairs

    def label_of(self, value):
        return dict(self.choices).get(value, value)


# The industry and working week sit on Plane's General workspace settings page, which only the super user opens
# (settings_guard.py).
COMPANY_SUPER_USER_ONLY = (
    "Only the super user (the instance admin) changes the industry and the working days and hours, on the "
    "workspace's General settings page."
)

# Members create and change work as Plane and their place on the org chart allow, in every workspace (ADR 0026). True
# brings back ADR 0021's rule, where only admins do and a member changes a work item's status (member_guard.py).
MEMBERS_ONLY_READ = False

SETTINGS = {
    "industry": Definition(
        "",
        "choice",
        0,
        0,
        "Industry",
        "The industry the company works in.",
        admin_only=COMPANY_SUPER_USER_ONLY,
        super_user_only=True,
        choices=tuple((name, name) for name in INDUSTRIES),
    ),
    "working_week": Definition(
        {"days": list(DAYS[:5]), "start": "09:00", "end": "18:00"},
        "week",
        0,
        0,
        "Working days and hours",
        "The days the company works and its hours on each of them, for timing KPIs and deadlines.",
        admin_only=COMPANY_SUPER_USER_ONLY,
        super_user_only=True,
    ),
    "level_term": Definition(
        "Level",
        "text",
        1,
        30,
        "What a step of the ladder is called",
        "Level, Band, Grade, or the company's own word. The Org structure page uses it in its labels.",
    ),
    "open_task_limit": Definition(
        10,
        "int",
        1,
        200,
        "Open tasks before a warning",
        "Assigning to someone who already has this many open tasks asks for a confirmation; taking a task "
        "from the queue is refused at this number.",
    ),
    "escalation_days": Definition(
        2,
        "int",
        0,
        60,
        "Working days overdue before a ticket escalates",
        "An open ticket this many working days past its deadline goes to the team lead, and after the same "
        "again to the role above. 0 switches escalation off.",
    ),
    "archive_days": Definition(
        30,
        "int",
        0,
        3650,
        "Days after Done before a ticket is archived",
        "Done and Cancelled tickets are archived this many days after they closed. 0 = never.",
    ),
    # How long TeamOS keeps what grows every day (retention.py).
    "notification_days": Definition(
        90,
        "int",
        0,
        3650,
        "Days a notification is kept",
        "Notifications, read or not, are removed this many days after they were sent; an overdue notice stays "
        "while its task is open. 0 = kept for ever.",
    ),
    "delivery_days": Definition(
        30,
        "int",
        0,
        3650,
        "Days a hook's delivery is kept",
        "Each intake hook's delivery log, with what was sent, keeps this many days. 0 = kept for ever.",
    ),
    "audit_days": Definition(
        0,
        "int",
        0,
        3650,
        "Days the audit trail keeps a change",
        "Changes older than this are removed from the audit trail, and one row says so. 0 = kept for ever.",
        admin_only="Only an admin of the workspace changes how long the audit trail keeps a change: it removes the "
        "company's record of who changed what.",
    ),
}

NOT_ALLOWED = (
    "You may not change this workspace's settings: only an admin of the workspace, or a role that may manage "
    "the company set-up, changes them."
)


def invalid(key, message):
    return TeamosError(message, code="invalid", fields={key: message})


def clean_time(key, setting, value, which):
    """ "HH:MM" on a 24-hour clock, as typed into a time field; the minutes as a number, to compare."""
    if isinstance(value, str) and len(value) == 5 and value[2] == ":" and (value[:2] + value[3:]).isdigit():
        hours, minutes = int(value[:2]), int(value[3:])
        if hours < 24 and minutes < 60:
            return hours * 60 + minutes
    raise invalid(key, f"{setting.label}: the {which} time is a time of day, such as 09:00.")


def clean_week(key, setting, value):
    """{"days": [...], "start": "HH:MM", "end": "HH:MM"}: the days stored Monday first, each once."""
    if not isinstance(value, dict) or set(value) != {"days", "start", "end"}:
        raise invalid(key, f"{setting.label}: send the days, the start time and the end time.")
    days = value["days"]
    if not isinstance(days, list) or any(day not in DAYS for day in days):
        raise invalid(key, f"{setting.label}: the days are among {', '.join(DAYS)}.")
    if not days:
        raise invalid(key, f"{setting.label}: pick at least one working day.")
    start = clean_time(key, setting, value["start"], "start")
    end = clean_time(key, setting, value["end"], "end")
    if end <= start:
        raise invalid(key, f"{setting.label}: the day ends after it starts.")
    return {"days": [day for day in DAYS if day in days], "start": value["start"], "end": value["end"]}


def clean(key, value):
    """The value as it is stored, or TeamosError with the reason."""
    if key not in SETTINGS:
        raise invalid(key, f'There is no setting "{key}". The settings are: {", ".join(SETTINGS)}.')
    setting = SETTINGS[key]
    if setting.kind == "choice":
        # Required once set: "" is only the default of a workspace that has not picked one yet.
        if not isinstance(value, str) or value not in dict(setting.choices):
            raise invalid(key, f"{setting.label}: pick one from the list.")
        return value
    if setting.kind == "week":
        return clean_week(key, setting, value)
    if setting.kind == "int":
        if isinstance(value, bool) or not isinstance(value, int):
            raise invalid(key, f"{setting.label}: type a whole number.")
        if not setting.low <= value <= setting.high:
            raise invalid(key, f"{setting.label}: type a number from {setting.low} to {setting.high}.")
        return value
    if not isinstance(value, str):
        raise invalid(key, f"{setting.label}: type a word.")
    value = " ".join(value.split())
    if not setting.low <= len(value) <= setting.high:
        raise invalid(key, f"{setting.label}: from {setting.low} to {setting.high} characters.")
    return value


def values_of(workspace):
    """{key: value} of every setting, its default where it has no usable row."""
    stored = dict(Setting.objects.filter(workspace=workspace, key__in=list(SETTINGS)).values_list("key", "value"))
    out = {}
    for key, setting in SETTINGS.items():
        out[key] = copy.deepcopy(setting.default)  # the working week's default is a dict: never share it
        if key in stored:
            try:
                out[key] = clean(key, stored[key])
            except TeamosError:
                pass
    return out


def get(workspace, key):
    return values_of(workspace)[key]


@dataclass(frozen=True)
class WorkingWeek:
    weekdays: frozenset  # Python's weekday(): 0 is Monday
    start: time
    end: time

    def is_working_day(self, day):
        return day.weekday() in self.weekdays


def working_week(workspace):
    """The workspace's working days and hours, ready for timing: its weekdays as Python numbers, its times as
    times."""
    week = get(workspace, "working_week")

    def at(text):
        return time(int(text[:2]), int(text[3:]))

    return WorkingWeek(frozenset(DAYS.index(day) for day in week["days"]), at(week["start"]), at(week["end"]))


def plural(word):
    """Band -> Bands, Class -> Classes, Category -> Categories."""
    low = word.lower()
    if low.endswith(("s", "x", "z", "ch", "sh")):
        return word + "es"
    if low.endswith("y") and len(low) > 1 and low[-2] not in "aeiou":
        return word[:-1] + "ies"
    return word + "s"


def terms(workspace, values=None):
    """The company's own word for a step of the ladder, for the pages: singular and plural."""
    term = (values or values_of(workspace))["level_term"]
    return {"level": term, "levels": plural(term)}


def may_change(access, setting):
    """Whether this reader, who may edit the settings at all, may change this one."""
    if setting.admin_only is None:
        return True
    if setting.super_user_only:
        return access.edits_chart  # the instance admin
    return access.is_admin


def listing(access, values=None):
    """What GET answers: every setting with its value, default, label, help and limits, and whether the reader may
    change it."""
    values = values or values_of(access.workspace)
    can_edit = access.can("can_edit_chart")
    return {
        "settings": [
            {
                "key": key,
                "value": values[key],
                "default": copy.deepcopy(setting.default),
                "kind": setting.kind,
                "label": setting.label,
                "help": setting.help,
                "min": setting.low,
                "max": setting.high,
                "editable": can_edit and may_change(access, setting),
                "admin_only": setting.admin_only,
                "choices": [{"value": value, "label": label} for value, label in setting.choices],
            }
            for key, setting in SETTINGS.items()
        ],
        "can_edit": can_edit,
        "terms": terms(access.workspace, values),
    }


def days_in_words(days):
    """Monday to Friday; Sunday to Thursday; Monday, Wednesday and Friday. A run of three days or more that
    follows the week round (Saturday to Wednesday) reads as one."""
    picked = [DAYS.index(day) for day in days]
    if len(picked) == 7:
        return "Every day"
    # Start the week after a day off, so a run across Sunday reads as one.
    first = next(i for i in range(7) if (i - 1) % 7 not in picked and i in picked)
    ordered = sorted(picked, key=lambda i: (i - first) % 7)
    if len(ordered) >= 3 and all((b - a) % 7 == 1 for a, b in zip(ordered, ordered[1:])):
        return f"{DAY_NAMES[ordered[0]]} to {DAY_NAMES[ordered[-1]]}"
    names = [DAY_NAMES[i] for i in sorted(picked)]
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def in_words(value, key=None):
    if key and SETTINGS[key].kind == "choice" and value != "":
        return f'"{SETTINGS[key].label_of(value)}"'
    if isinstance(value, dict):
        return f"{days_in_words(value['days'])}, {value['start']} to {value['end']}"
    if value == "":
        return "none"
    return f'"{value}"' if isinstance(value, str) else str(value)


def summary_of(before, changed):
    """The audit row's words: "Industry, none → "Insurance"; Working days and hours, …"."""
    return "; ".join(
        f"{SETTINGS[key].label}, {in_words(before[key], key)} → {in_words(value, key)}"
        for key, value in changed.items()
    )


def start_with(workspace, actor, wanted, where):
    """A new workspace's first values, given before it existed (God mode's setup: instance_setup.py). Saves those
    that pass and differ from the default, with one audit row; one that no longer passes is skipped."""
    before = values_of(workspace)
    changed = {}
    for key, value in wanted.items():
        try:
            value = clean(key, value)
        except TeamosError:
            continue
        if value != before[key]:
            changed[key] = value
    for key, value in changed.items():
        Setting.objects.update_or_create(workspace=workspace, key=key, defaults={"value": value})
    if changed:
        audit.record(
            workspace,
            actor,
            "settings",
            "settings_changed",
            "setting",
            None,
            f"Set from {where}: {summary_of(before, changed)}",
            before={key: before[key] for key in changed},
            after=changed,
        )
    return list(changed)


def change(access, body):
    """PATCH: {key: value, ...}. Saves those that differ, in one transaction with their audit row, and
    answers the listing with "changed", the keys it saved. Nothing is saved when any value is refused."""
    if not access.can("can_edit_chart"):
        raise TeamosError(NOT_ALLOWED, code="not_allowed", status=403)
    if not isinstance(body, dict):
        raise TeamosError("Send the settings to change as a JSON object: {key: value}.", code="invalid")
    wanted = {key: clean(key, value) for key, value in body.items()}
    workspace = access.workspace
    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(%s, hashtext(%s))", [CHANGE_LOCK, str(workspace.id)])
        before = values_of(workspace)
        changed = {key: value for key, value in wanted.items() if value != before[key]}
        for key in changed:
            if not may_change(access, SETTINGS[key]):
                code = "super_user_only" if SETTINGS[key].super_user_only else "admin_only"
                raise TeamosError(SETTINGS[key].admin_only, code=code, status=403)
        for key, value in changed.items():
            Setting.objects.update_or_create(workspace=workspace, key=key, defaults={"value": value})
        if changed:
            access.record(
                "settings",
                "settings_changed",
                "setting",
                None,
                "Changed settings: " + summary_of(before, changed),
                before={key: before[key] for key in changed},
                after=changed,
            )
        values = {**before, **changed}
    return {**listing(access, values), "changed": list(changed)}
