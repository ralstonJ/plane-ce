# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""The date that places a work item on Plane's calendar: any of its dates, not only the due date.

Plane's calendar asks for the work items grouped by target_date, within the days it shows. For another date the
web app asks for the group teamos_day_<date> instead, with a parameter of the same name for the days
(YYYY-MM-DD;after,YYYY-MM-DD;before, or one day), where <date> is created_at, updated_at or completed_at, or the
id of a date field of the company's, without its dashes. (Plane groups by start_date itself.) Marked lines hand
such a name here: plane/utils/issue_filters.py for the days, plane/utils/grouper.py for the groups, and
plane/utils/paginator.py, which lets it through only on a queryset with_day() prepared.

The day of a date and time field is the workspace's, as the field reads everywhere else; the day of Plane's own
moments is the signed-in person's, as Plane activates their time zone for each request.
"""

import datetime
import re
import uuid

from django.db.models import OuterRef, Subquery
from django.db.models.functions import TruncDate
from rest_framework import status
from rest_framework.exceptions import ParseError
from rest_framework.response import Response

from . import field_values, work_items
from .errors import TeamosError
from .models import Field, FieldValue, WorkItemTemplateField
from .views import WorkspaceEndpoint

PREFIX = "teamos_day_"
MOMENTS = ("created_at", "updated_at", "completed_at")
DATES = ("date", "datetime")  # the types of field that have a day
TIME = re.compile(r"([01]\d|2[0-3]):[0-5]\d", re.ASCII)
WITHOUT = "teamos_day_none"  # the search for work items without the date named


def is_name(name):
    return isinstance(name, str) and name.startswith(PREFIX)


def name_of(field):
    return PREFIX + field.id.hex


def source(name):
    """What the name stands for: one of MOMENTS, or the date field. 400 for anything else."""
    rest = name[len(PREFIX) :]
    if rest in MOMENTS:
        return rest
    try:
        field = Field.objects.select_related("workspace").filter(id=uuid.UUID(hex=rest), type__in=DATES).first()
    except ValueError:
        field = None
    if field is None or name_of(field) != name:
        raise ParseError("The calendar's date is not a date field of this workspace: choose another date.")
    return field


# ---- Plane's list of work items ----------------------------------------------------------------------------------
def window(raw):
    """(first, last) of the days asked for, as Plane's calendar sends them; the same day twice for one day."""
    try:
        parts = [part.split(";") for part in str(raw).split(",")]
        if len(parts) == 1 and len(parts[0]) == 1:
            day = datetime.date.fromisoformat(parts[0][0])
            return day, day
        days = {side: datetime.date.fromisoformat(day) for day, side in parts}
        return days["after"], days["before"]
    except (KeyError, ValueError):
        raise ParseError("Send the calendar's days as YYYY-MM-DD, or YYYY-MM-DD;after,YYYY-MM-DD;before.") from None


def day_filters(params, prefix=""):
    """The filter for the days asked for, as Plane's issue_filters() returns its own; {} when none is."""
    name = next((key for key in params if is_name(key) and key != WITHOUT), None)
    if name is None:
        return {}
    first, last = window(params.get(name))
    date = source(name)
    if date in MOMENTS:
        return {f"{prefix}{date}__date__gte": first, f"{prefix}{date}__date__lte": last}
    values = FieldValue.objects.filter(field=date)
    if date.type == "date":
        values = values.filter(value_date__gte=first, value_date__lte=last)
    else:
        zone = field_values.zone_of(date.workspace)
        start, end = (
            datetime.datetime.combine(day, datetime.time.min, tzinfo=zone)
            for day in (first, last + datetime.timedelta(days=1))
        )
        values = values.filter(value_datetime__gte=start, value_datetime__lt=end)
    return {f"{prefix}id__in": values.values("issue_id")}


def with_day(queryset, name):
    """The work items with their day under the group's name; untouched when the group is one of Plane's."""
    if not is_name(name):
        return queryset
    date = source(name)
    if date in MOMENTS:
        return queryset.annotate(**{name: TruncDate(date)})
    values = FieldValue.objects.filter(issue_id=OuterRef("pk"), field=date)
    if date.type == "date":
        return queryset.annotate(**{name: Subquery(values.values("value_date")[:1])})
    day = TruncDate("value_datetime", tzinfo=field_values.zone_of(date.workspace))
    return queryset.annotate(**{name: Subquery(values.annotate(day=day).values("day")[:1])})


def days(queryset, name):
    """The days the work items fall on: the calendar's groups."""
    return list(with_day(queryset, name).order_by(name).values_list(name, flat=True).distinct())


def has_day(queryset, name):
    """Whether with_day() gave the queryset this name, so the paginator may group by it."""
    return is_name(name) and queryset is not None and name in queryset.query.annotations


def without_day(queryset, name):
    """The work items that may be put on a day of the calendar: those without the date named, which have the
    field when it is one. All of them when no date is named."""
    if name == "start_date":
        return queryset.filter(start_date__isnull=True)
    if not is_name(name):
        return queryset
    date = source(name)
    if date in MOMENTS:
        return queryset.none()
    empty = {f"{field_values.COLUMNS[date.type]}__isnull": True}
    return queryset.filter(id__in=FieldValue.objects.filter(field=date, **empty).values("issue_id"))


# ---- the calendar's choice of dates, and a card moved to another day -----------------------------------------------
def fields_with_a_day(project):
    """[(date field, id of the template a work item added on the calendar is made from)]: the fields of the
    project's templates, the default template's first; then those only its work items still have, with None."""
    uses = (
        WorkItemTemplateField.objects.filter(
            template__project=project, template__deleted_at__isnull=True, field__type__in=DATES
        )
        .select_related("field")
        .order_by("-template__is_default", "template__name", "position")
    )
    found = {}
    for use in uses:
        found.setdefault(use.field_id, (use.field, use.template_id))
    kept = Field.objects.filter(
        id__in=FieldValue.objects.filter(issue__project=project).values("field_id"),
        type__in=DATES,
        retired_at__isnull=True,
    ).exclude(id__in=list(found))
    return [*found.values(), *((field, None) for field in kept.order_by("label"))]


def listing(project):
    return {
        "dates": [
            {
                "name": name_of(field),
                "label": field.label,
                "key": field.key,
                "type": field.type,
                "template_id": str(template_id) if template_id else None,
            }
            for field, template_id in fields_with_a_day(project)
        ]
    }


def move(access, project, body):
    """Puts a work item on another day: its field gets that day. A date and time keeps its time of day, or gets the
    "time" (HH:MM) sent with the day, as the hours of a week do."""
    body = body if isinstance(body, dict) else {}
    name, raw_id, raw_day, time = body.get("date"), body.get("work_item"), body.get("day"), body.get("time")
    try:
        issue_id, day = uuid.UUID(str(raw_id)), datetime.date.fromisoformat(str(raw_day))
    except ValueError:
        raise TeamosError('Send "date", "work_item" (its id) and "day" (YYYY-MM-DD).') from None
    field = source(name) if is_name(name) else None
    if not isinstance(field, Field):
        raise TeamosError("Only a work item's own date is changed by moving it on the calendar.")
    if time is not None:
        if field.type != "datetime":
            raise TeamosError(f'"{field.label}" is a date without a time, so it takes no "time".')
        if not isinstance(time, str) or not TIME.fullmatch(time):
            raise TeamosError('Send "time" as HH:MM, from 00:00 to 23:59.')
    issue = work_items.work_item_of(access, project, issue_id)
    work_items.require_edit(access, project, issue)
    value = day.isoformat()
    if time is not None:
        value = f"{value}T{time}"
    elif field.type == "datetime":
        row = FieldValue.objects.filter(issue=issue, field=field, value_datetime__isnull=False).first()
        time = field_values.local_moment(row.value_datetime, project.workspace)[11:] if row else "00:00"
        value = f"{value}T{time}"
    work_items.change(access, project, issue, {"values": {field.key: value}})
    return {"day": day.isoformat()}


class CalendarDates(WorkspaceEndpoint):
    """GET /api/teamos/workspaces/<slug>/projects/<project_id>/calendar-dates/: the company's own dates the
    project's calendar can show its work items by. POST {"date", "work_item", "day"} moves one to a day,
    and with "time" to that time of it."""

    def get(self, request, slug, project_id):
        project = work_items.project_of(self.access, project_id)
        work_items.require_read(self.access, project)
        return Response(listing(project), status=status.HTTP_200_OK)

    def post(self, request, slug, project_id):
        project = work_items.project_of(self.access, project_id)
        return Response(move(self.access, project, request.data), status=status.HTTP_200_OK)
