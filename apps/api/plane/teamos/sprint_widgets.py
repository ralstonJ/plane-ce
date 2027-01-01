# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""The widget kinds that compare sprints: Plane's cycles of the projects that use them (ADR 0039).

A sprint is a cycle with a start and an end date, not archived, of a project the viewer is in. Its work items
are those in the cycle now that the dashboards count for the viewer (widgets.counted_work_items: for anyone but an
admin, those assigned to them), cancelled ones left out: closed are the completed ones, open the rest. A sprint
counts in the stretch of time it ends in; a stretch of days up to now also has the sprint that is running.

Added to a sprint are the work items put in it at any time, those moved out again too: the ones in it now and the
ones Plane's activity says were put in it (a work item's activity lines of the field "cycles", which the Linear
import writes as well).

Carried over from a sprint are the work items moved from it to a later sprint: an activity line that changes the
cycle from this one to one that starts after it. A work item taken out of a sprint and put in none is not one.

Every kind counts one stretch (the last 7, 30 or 90 days) or two quarters side by side, and the page may look at
another without saving it (GET …/data/?period=…&quarter_a=…&quarter_b=…)."""

import datetime
from collections import Counter
from zoneinfo import ZoneInfo

from django.db.models import Count, Q
from django.utils import timezone

from . import widget_items
from .kpi_measures import quarter_days
from .kpis import quarter_before, quarter_label, quarter_of
from .field_values import person_name
from .permissions import workspace_today
from .plane import Cycle, CycleIssue, IssueActivity, IssueAssignee
from .widgets import (
    NO_PROJECTS,
    TWICE,
    Kind,
    Option,
    counted_work_items,
    invalid,
    memberships,
    projects_in_scope,
    register,
    visible_projects,
)

QUARTERS = "quarters"
DAYS = {"7d": 7, "30d": 30, "90d": 90}
MAX_SPRINTS = 30  # of one stretch: the latest ones
PERIOD = Option(
    "period",
    "Compare",
    (
        ("7d", "The sprints of the last 7 days"),
        ("30d", "The sprints of the last 30 days"),
        ("90d", "The sprints of the last 90 days"),
        (QUARTERS, "Two quarters, side by side"),
    ),
    "90d",
    "A sprint counts in the stretch of time it ends in.",
)


def quarter_choices(workspace):
    """The eight quarters up to today's, the latest first."""
    year, quarter = quarter_of(workspace_today(workspace))
    rows = []
    for _ in range(8):
        rows.append((f"{year}-{quarter}", quarter_label(year, quarter)))
        year, quarter = quarter_before(year, quarter)
    return tuple(rows)


QUARTER_A = Option("quarter_a", "First quarter", (("last", "Last quarter"),), "last", source=quarter_choices)
QUARTER_B = Option("quarter_b", "Second quarter", (("this", "This quarter"),), "this", source=quarter_choices)
OPTIONS = (PERIOD, QUARTER_A, QUARTER_B)


def quarter_named(workspace, choice):
    year, quarter = quarter_of(workspace_today(workspace))
    if choice == "last":
        return quarter_before(year, quarter)
    try:
        named_year, named_quarter = (int(part) for part in str(choice).split("-"))
        if 1 <= named_quarter <= 4:
            return named_year, named_quarter
    except ValueError:
        pass
    return year, quarter


def stretches_of(access, config):
    """[(label, start, end, with the running sprint)]: the one stretch of days, or the two quarters."""
    zone = ZoneInfo(access.workspace.timezone or "UTC")
    now = timezone.now()
    if config["period"] != QUARTERS:
        days = DAYS[config["period"]]
        return [(f"Last {days} days", now - datetime.timedelta(days=days), now, True)]
    out = []
    for key in ("quarter_a", "quarter_b"):
        year, quarter = quarter_named(access.workspace, config[key])
        first, last = quarter_days(year, quarter)
        start = datetime.datetime.combine(first, datetime.time.min, tzinfo=zone)
        end = datetime.datetime.combine(last + datetime.timedelta(days=1), datetime.time.min, tzinfo=zone)
        out.append((quarter_label(year, quarter), start, end, False))
    return out


def percent(part, whole):
    return round(100 * part / whole) if whole else None


def sprints_of(access, config):
    """[(the stretch's label, its sprints the oldest first, how many older ones are left out)], a stretch each."""
    projects = projects_in_scope(access, config)
    cycles = Cycle.objects.filter(
        project_id__in=projects.values("id"),
        archived_at__isnull=True,
        deleted_at__isnull=True,
        start_date__isnull=False,
        end_date__isnull=False,
    )
    now = timezone.now()
    found = []
    for label, start, end, running in stretches_of(access, config):
        rows = cycles.filter(end_date__gte=start, end_date__lt=end)
        if running:
            rows = cycles.filter(end_date__gte=start, start_date__lte=now)
        latest = list(
            rows.order_by("-end_date").values("id", "name", "start_date", "end_date", "project__identifier")[
                :MAX_SPRINTS
            ]
        )
        found.append((label, latest[::-1], max(0, rows.count() - len(latest))))
    return found


def named(found):
    """{a sprint's id: its name, with its project's identifier when the sprints are of several projects}."""
    several = len({row["project__identifier"] for _, rows, _ in found for row in rows}) > 1
    return {
        row["id"]: f"{row['project__identifier']} · {row['name']}" if several else row["name"]
        for _, rows, _ in found
        for row in rows
    }


def groups_of(access, config):
    """A group a stretch: its sprints, the oldest first, each with its work items closed, open and added (the
    module's docstring), and the totals."""
    found, now = sprints_of(access, config), timezone.now()
    ids = [row["id"] for _, rows, _ in found for row in rows]
    counts = {}
    items = counted_work_items(access)
    for row in (
        CycleIssue.objects.filter(cycle_id__in=ids, deleted_at__isnull=True, issue_id__in=items.values("id"))
        .exclude(issue__state__group="cancelled")
        .values("cycle_id", "issue__state__group")
        .annotate(n=Count("id"))
        .order_by()
    ):
        at = counts.setdefault(row["cycle_id"], {"closed": 0, "open": 0})
        at["closed" if row["issue__state__group"] == "completed" else "open"] += row["n"]
    added = {}
    for cycle_id, issue_id in (
        CycleIssue.objects.filter(cycle_id__in=ids, deleted_at__isnull=True, issue_id__in=items.values("id"))
        .exclude(issue__state__group="cancelled")
        .values_list("cycle_id", "issue_id")
    ):
        added.setdefault(cycle_id, set()).add(issue_id)
    for cycle_id, issue_id in (
        IssueActivity.objects.filter(field="cycles", new_identifier__in=ids, issue_id__in=items.values("id"))
        .exclude(issue__state__group="cancelled")
        .values_list("new_identifier", "issue_id")
    ):
        added.setdefault(cycle_id, set()).add(issue_id)
    names = named(found)
    groups = []
    for label, rows, more in found:
        sprints = []
        for row in rows:
            have = counts.get(row["id"], {"closed": 0, "open": 0})
            total = have["closed"] + have["open"]
            sprints.append(
                {
                    "id": row["id"],
                    "name": names[row["id"]],
                    "start": row["start_date"],
                    "end": row["end_date"],
                    "running": row["start_date"] <= now < row["end_date"],
                    "total": total,
                    "closed": have["closed"],
                    "open": have["open"],
                    "added": len(added.get(row["id"], ())),
                    "percent": percent(have["closed"], total),
                }
            )
        total, closed = sum(s["total"] for s in sprints), sum(s["closed"] for s in sprints)
        groups.append(
            {
                "label": label,
                "sprints": sprints,
                "more": more,
                "totals": {
                    "sprints": len(sprints),
                    "total": total,
                    "closed": closed,
                    "open": total - closed,
                    "percent": percent(closed, total),
                    "closed_per_sprint": round(closed / len(sprints), 1) if sprints else None,
                },
            }
        )
    return groups


def said(access, config):
    hidden = 0
    if config.get("projects"):
        mine = {str(i) for i in visible_projects(access.user, access.workspace).values_list("id", flat=True)}
        hidden = sum(1 for project in config["projects"] if project not in mine)
    no_projects = not memberships(access.user, access.workspace).exists()
    return {
        "mode": QUARTERS if config["period"] == QUARTERS else "period",
        "period": config["period"],
        "quarter_a": config["quarter_a"],
        "quarter_b": config["quarter_b"],
        "hidden_projects": hidden,
        "note": NO_PROJECTS if no_projects else None,
    }


def sprints_data(access, config):
    return {"groups": groups_of(access, config), **said(access, config)}


def flow_data(access, config):
    """Lines of the work items closed in each sprint and added to it: a point a sprint, by name, for a stretch of days;
    for two quarters, a point the first, second, … sprint of each, and a pair of lines a quarter."""
    groups = groups_of(access, config)
    out = {"unit": "sprint", "more": 0, "minutes": False, **said(access, config)}
    if config["period"] != QUARTERS:
        [group] = groups
        return {
            **out,
            "points": [s["name"] for s in group["sprints"]],
            "series": [
                {"id": "closed", "label": "Closed", "values": [s["closed"] for s in group["sprints"]]},
                {"id": "added", "label": "Added", "values": [s["added"] for s in group["sprints"]]},
            ]
            if group["sprints"]
            else [],
        }
    longest = max(len(group["sprints"]) for group in groups)
    series = []
    for k, group in enumerate(groups):
        for key, word in (("closed", "closed"), ("added", "added")):
            values = [s[key] for s in group["sprints"]]
            series.append(
                {
                    "id": f"{key}_{k}",
                    "label": f"{group['label']} {word}",
                    "values": values + [0] * (longest - len(values)),
                }
            )
    return {**out, "points": [f"Sprint {n + 1}" for n in range(longest)], "series": series if longest else []}


def lists_of(access, sprint):
    """{closed, added: (how its list is headed, the work items)} of one sprint, as groups_of counts them."""
    items = counted_work_items(access).exclude(state__group="cancelled")
    inside = CycleIssue.objects.filter(cycle_id=sprint, deleted_at__isnull=True).values("issue_id")
    put = IssueActivity.objects.filter(field="cycles", new_identifier=sprint).values("issue_id")
    return {
        "closed": ("Closed in", items.filter(id__in=inside, state__group="completed")),
        "added": ("Added to", items.filter(Q(id__in=inside) | Q(id__in=put))),
    }


def flow_items(access, config, element):
    """The work items behind one point of the line chart (widget_items.py): those closed in the sprint at that
    point and those added to it, as groups_of counts them; for two quarters, of that sprint of each."""
    found = sprints_of(access, config)
    names = named(found)
    point = widget_items.point_in(element, max((len(rows) for _, rows, _ in found), default=0))
    quarters, out = config["period"] == QUARTERS, []
    for k, (label, rows, _) in enumerate(found):
        if point >= len(rows):
            continue
        sprint = rows[point]["id"]
        of = f"{label} · {names[sprint]}" if quarters else names[sprint]
        for key, (words, items) in lists_of(access, sprint).items():
            out.append((f"{key}_{k}" if quarters else key, f"{words} {of}", items))
    return out


# ---- Two bars a sprint, side by side: what each of the two is set to show ------------------------------------
SHOWS = (("closed", "Closed"), ("added", "Added"))
FIRST = Option("first", "First bar", SHOWS, "closed")
SECOND = Option("second", "Second bar", SHOWS, "added")


def two_different(config):
    if config["first"] == config["second"]:
        raise invalid("second", "Second bar: choose the one the first bar does not show.")


def bars_data(access, config):
    """A bar chart's figures, two bars a sprint: what the first bar and the second are set to show, the work items
    closed in the sprint or those added to it. A point a sprint, by name; for two quarters, the sprints of both,
    the first quarter's first, each with its quarter. `more` is how many older sprints are left out."""
    groups = groups_of(access, config)
    quarters = config["period"] == QUARTERS
    sprints = [
        (f"{group['label']} · {sprint['name']}" if quarters else sprint["name"], sprint)
        for group in groups
        for sprint in group["sprints"]
    ]
    words = dict(SHOWS)
    return {
        "unit": "sprint",
        "minutes": False,
        "points": [name for name, _ in sprints],
        "series": [
            {"id": key, "label": words[key], "values": [sprint[key] for _, sprint in sprints]}
            for key in (config["first"], config["second"])
        ]
        if sprints
        else [],
        "more": sum(group["more"] for group in groups),
        **said(access, config),
    }


def bars_items(access, config, element):
    """The work items behind the two bars of one sprint (widget_items.py): a list a bar, in the bars' order."""
    found = sprints_of(access, config)
    names = named(found)
    order = [(label, row["id"]) for label, rows, _ in found for row in rows]
    label, sprint = order[widget_items.point_in(element, len(order))]
    of = f"{label} · {names[sprint]}" if config["period"] == QUARTERS else names[sprint]
    lists = lists_of(access, sprint)
    return [(key, f"{lists[key][0]} {of}", lists[key][1]) for key in (config["first"], config["second"])]


# ---- Carried over: the work items each sprint passed on to a later one, by assignee -------------------------
SPLIT = Option(
    "split",
    "Each bar",
    (("assignee", "Split by assignee"), ("none", "Combined")),
    "assignee",
    "By the people the work items are assigned to today.",
)
MAX_PEOPLE = 8  # beyond them, the people with the fewest carried over are one part of a bar, "Others"
CARRY_ITEMS = 100  # of a bar, for the page to list
NOBODY, OTHERS = "none", "others"
TODAY = "Assignees are the ones a work item has today, not when it was moved."


def carry_data(access, config):
    """A bar chart's figures, a bar a sprint: the work items carried over from it (the module's docstring), each
    bar with its work items for the page to list, and split by assignee when asked. For two quarters, the sprints
    of both, the first quarter's first."""
    found = sprints_of(access, config)
    names = named(found)
    order = [row for _, rows, _ in found for row in rows]
    if config["period"] == QUARTERS:  # a sprint is of one quarter: its label says which
        for label, rows, _ in found:
            for row in rows:
                names[row["id"]] = f"{label} · {names[row['id']]}"
    items = counted_work_items(access)
    moves = list(
        IssueActivity.objects.filter(
            field="cycles",
            verb="updated",
            old_identifier__in=[row["id"] for row in order],
            new_identifier__isnull=False,
            issue_id__in=items.values("id"),
        )
        .exclude(issue__state__group="cancelled")
        .order_by("created_at")
        .values("old_identifier", "new_identifier", "issue_id", "created_at")
    )
    starts = {row["id"]: row["start_date"] for row in order}
    later = dict(Cycle.objects.filter(id__in={m["new_identifier"] for m in moves}).values_list("id", "start_date"))
    to = dict(Cycle.objects.filter(id__in=later).values_list("id", "name"))
    carried = {row["id"]: {} for row in order}  # {sprint: {work item: its last move out of the sprint}}
    for move in moves:
        new = later.get(move["new_identifier"])
        if new is None or new > starts[move["old_identifier"]]:
            carried[move["old_identifier"]][move["issue_id"]] = move
    ids = {issue_id for rows in carried.values() for issue_id in rows}
    rows = {row.id: row for row in items.filter(id__in=ids).select_related("project", "state")}
    people, who = {}, {}
    for row in IssueAssignee.objects.filter(issue_id__in=ids, deleted_at__isnull=True).select_related("assignee"):
        people.setdefault(row.issue_id, []).append(str(row.assignee_id))
        who[str(row.assignee_id)] = person_name(row.assignee)
    split = config["split"] == "assignee"
    # Someone who is shown their own figures only (ADR 0043) is the one part of a split bar.
    only = None if access.counts_everyone else str(access.user.id)
    counts = {}
    for sprint, moved in carried.items():
        counts[sprint] = Counter(
            person
            for issue_id in moved
            for person in people.get(issue_id) or [NOBODY]
            if only is None or person == only
        )
    ranked = Counter()
    for count in counts.values():
        ranked.update(count)
    kept = [p for p, _ in sorted(ranked.items(), key=lambda at: (-at[1], who.get(at[0], "").lower())) if p != NOBODY]
    kept, rest = kept[:MAX_PEOPLE], set(kept[MAX_PEOPLE:])
    groups = [{"id": person, "label": who[person]} for person in kept]
    if rest:
        groups.append({"id": OTHERS, "label": "Others"})
    if ranked[NOBODY]:
        groups.append({"id": NOBODY, "label": "Unassigned"})
    bars = []
    for row in order:
        moved, count = carried[row["id"]], counts[row["id"]]
        latest = sorted(moved.values(), key=lambda move: move["created_at"], reverse=True)[:CARRY_ITEMS]
        bar = {
            "id": str(row["id"]),
            "label": names[row["id"]],
            "total": len(moved),
            "items": [
                {
                    "id": move["issue_id"],
                    "key": f"{rows[move['issue_id']].project.identifier}-{rows[move['issue_id']].sequence_id}",
                    "name": rows[move["issue_id"]].name,
                    "state": rows[move["issue_id"]].state.name if rows[move["issue_id"]].state else None,
                    "state_group": rows[move["issue_id"]].state.group if rows[move["issue_id"]].state else None,
                    "assignees": sorted((who[p] for p in people.get(move["issue_id"], [])), key=str.lower),
                    "since": move["created_at"],
                    "to": to.get(move["new_identifier"]),
                }
                for move in latest
                if move["issue_id"] in rows
            ],
        }
        if split:
            bar["counts"] = {
                **{person: count[person] for person in kept},
                **({OTHERS: sum(count[person] for person in rest)} if rest else {}),
                **({NOBODY: count[NOBODY]} if ranked[NOBODY] else {}),
            }
        bars.append(bar)
    return {
        "by": "sprint",
        "stack": split and bool(groups),
        "groups": groups if split else [],
        "bars": bars,
        "more": sum(more for _, _, more in found),
        "total": sum(bar["total"] for bar in bars),
        "notes": [TWICE, TODAY] if split else [],
        **said(access, config),
    }


for _kind in (
    Kind(
        key="sprints",
        label="Sprints compared",
        description="A row for each sprint (a cycle) of the projects that use them: its work items, how many were "
        "closed and how many stayed open; over the last 7, 30 or 90 days, or two quarters side by side.",
        width=12,
        height=3,
        data=sprints_data,
        options=OPTIONS,
        filters=False,
    ),
    Kind(
        key="sprint_flow",
        label="Sprints: closed and added",
        description="A line chart of the work items closed in each sprint and added to it; over the last 7, 30 or 90 "
        "days, or two quarters against each other.",
        width=12,
        height=2,
        data=flow_data,
        options=OPTIONS,
        filters=False,
    ),
    Kind(
        key="sprint_bars",
        label="Sprints: closed and added, as bars",
        description="Two bars side by side for each sprint: the work items closed in it and those added to it, "
        "whichever bar you set to show which; a sprint's bars open its work items. Over the last 7, 30 or 90 days, "
        "or two quarters.",
        width=12,
        height=3,
        data=bars_data,
        options=(*OPTIONS, FIRST, SECOND),
        filters=False,
        check=two_different,
    ),
    Kind(
        key="sprint_carry",
        label="Sprints: carried over",
        description="A bar a sprint: the work items moved from it to a later sprint, split by assignee or "
        "combined; a bar opens its work items. Over the last 7, 30 or 90 days, or two quarters.",
        width=12,
        height=3,
        data=carry_data,
        options=(*OPTIONS, SPLIT),
        filters=False,
    ),
):
    register(_kind)

widget_items.ITEMS["sprint_flow"] = flow_items
widget_items.ITEMS["sprint_bars"] = bars_items
