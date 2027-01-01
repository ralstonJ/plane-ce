# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""The template fields as columns of Plane's table of work items (the spreadsheet layout).

A project's columns are the company goal each work item is linked to (goals.py), which every project has, and the
fields of its templates. Each person chooses which of them they see (teamos_table_columns), as they do Plane's own
columns; until they choose, the company goal alone. The table asks for the values of the rows on screen, many at
a time.

The table also sorts by one of them: order_by=teamos_field__<field id> (a leading - for descending) in Plane's own
request for the work items, which a marked block of plane/utils/order_queryset.py hands to order_by_field().
The company goal's column is named "goal" where a field has its id.
"""

import uuid

from django.db.models import F, OuterRef, Subquery
from django.db.models.functions import Lower
from rest_framework import status
from rest_framework.response import Response

from . import field_values, work_items
from .errors import TeamosError
from .models import Field, FieldValue, GoalWorkItem, TableColumns, WorkItemTemplateField
from .plane import ROLE, Issue
from .views import WorkspaceEndpoint

MAX_WORK_ITEMS = 100  # in one request for values
ORDER = "teamos_field__"  # order_by=teamos_field__<field id>
SORT_NAME = "teamos_field_value"
GOAL = "goal"  # the company goal's column, where a field has its id
GOAL_COLUMN = {"field_id": GOAL, "key": "company_goal", "label": "Company goal", "type": "choice", "options": []}
# What a field of each type is sorted by: text without regard to case, a choice by its label, a person by name.
SORT_VALUES = {
    "text": Lower("value_text"),
    "number": F("value_number"),
    "date": F("value_date"),
    "datetime": F("value_datetime"),
    "choice": Lower("value_option__label"),
    "person": Lower("value_user__first_name"),
    "checkbox": F("value_bool"),
}


def order_by_field(queryset, param):
    """(the work items ordered by a template field's value, the name Plane's paginator orders by), or None when
    param does not name a field. Work items without a value come last, either way."""
    if not isinstance(param, str):
        return None
    descending = param.startswith("-")
    bare = param[1:] if descending else param
    if not bare.startswith(ORDER):
        return None
    if bare == ORDER + GOAL:
        value = (
            GoalWorkItem.objects.filter(issue_id=OuterRef("pk"), goal__retired_at__isnull=True)
            .annotate(sort_value=Lower("goal__name"))
            .values("sort_value")[:1]
        )
    else:
        try:
            field_id = uuid.UUID(bare[len(ORDER) :])
        except ValueError:
            return None
        field = Field.objects.filter(id=field_id).first()
        if field is None or field.type not in SORT_VALUES:
            return None
        value = (
            FieldValue.objects.filter(issue_id=OuterRef("pk"), field_id=field.id)
            .annotate(sort_value=SORT_VALUES[field.type])
            .values("sort_value")[:1]
        )
    order = F(SORT_NAME).desc(nulls_last=True) if descending else F(SORT_NAME).asc(nulls_last=True)
    queryset = queryset.annotate(**{SORT_NAME: Subquery(value)}).order_by(order, "-created_at")
    return queryset, f"-{SORT_NAME}" if descending else SORT_NAME


def fields_of(project):
    """The fields of the project's templates, each once: the default template's first, in its order."""
    uses = (
        WorkItemTemplateField.objects.filter(template__project=project, template__deleted_at__isnull=True)
        .select_related("field")
        .order_by("-template__is_default", "template__name", "position")
    )
    return list({use.field_id: use.field for use in uses}.values())


def columns(access, project):
    fields = fields_of(project)
    row = TableColumns.objects.filter(project=project, user=access.user).first()
    chosen = set(row.fields) if row else {GOAL}
    options = field_values.options_by_field(fields)
    return {
        "fields": [
            {**GOAL_COLUMN, "shown": GOAL in chosen},
            *(
                {
                    "field_id": str(f.id),
                    "key": f.key,
                    "label": f.label,
                    "type": f.type,
                    "options": [{"id": str(o.id), "label": o.label} for o in options.get(f.id, [])],
                    "shown": str(f.id) in chosen,
                }
                for f in fields
            ),
        ]
    }


def choose(access, project, body):
    shown = body.get("shown") if isinstance(body, dict) else None
    if not isinstance(shown, list) or any(not isinstance(item, str) for item in shown):
        raise TeamosError('Send the columns to show as "shown": [field id, …].', fields={"shown": "required"})
    known = [GOAL, *(str(field.id) for field in fields_of(project))]
    if any(item not in known for item in shown):
        raise TeamosError(
            f"One of these columns is no longer a field of the {project.name} project's templates: reload the page.",
            fields={"shown": "unknown"},
        )
    TableColumns.objects.update_or_create(
        project=project,
        user=access.user,
        defaults={"workspace": access.workspace, "fields": [item for item in known if item in shown]},
    )
    return columns(access, project)


def values(access, project, raw):
    """values: {work item id: {field id: its value as a person reads it}} of the project's work items among raw
    (ids with commas), and raw: the same with each value as a form sends it back, for every field the work item
    has (None for one left empty), so the table changes it in its cell. A guest who sees only their own work
    items in Plane gets only those."""
    ids = [part for part in (raw or "").split(",") if part]
    try:
        ids = [uuid.UUID(part) for part in ids]
    except ValueError:
        raise TeamosError("work_items must be work item ids, with commas.") from None
    if len(ids) > MAX_WORK_ITEMS:
        raise TeamosError(f"Ask for at most {MAX_WORK_ITEMS} work items at a time.")
    found = Issue.objects.filter(project=project, id__in=ids)
    guest = work_items.project_role(project, access.user) == ROLE.GUEST.value
    if guest and not access.is_admin and not project.guest_view_all_features:
        found = found.filter(created_by=access.user)
    out = {str(pk): {} for pk in found.values_list("id", flat=True)}
    rows = FieldValue.objects.filter(issue_id__in=list(out)).select_related(
        "field", "field__workspace", "value_option", "value_user"
    )
    sent = {pk: {} for pk in out}
    for row in rows:
        said = field_values.shown(row.field, row, [])
        sent[str(row.issue_id)][str(row.field_id)] = said["value"]
        if said["text"]:
            out[str(row.issue_id)][str(row.field_id)] = said["text"]
    links = GoalWorkItem.objects.filter(issue_id__in=list(out), goal__retired_at__isnull=True)
    for issue_id, name in links.values_list("issue_id", "goal__name"):
        out[str(issue_id)][GOAL] = name
    return {"values": out, "raw": sent}


class TableColumnList(WorkspaceEndpoint):
    """GET, PUT /api/teamos/workspaces/<slug>/projects/<project_id>/table-columns/: the template fields the table
    may show, and which of them the signed-in person shows ({"shown": [field id, …]})."""

    def get(self, request, slug, project_id):
        project = work_items.project_of(self.access, project_id)
        work_items.require_read(self.access, project)
        return Response(columns(self.access, project), status=status.HTTP_200_OK)

    def put(self, request, slug, project_id):
        project = work_items.project_of(self.access, project_id)
        work_items.require_read(self.access, project)
        return Response(choose(self.access, project, request.data), status=status.HTTP_200_OK)


class TableColumnValues(WorkspaceEndpoint):
    """GET …/projects/<project_id>/table-columns/values/?work_items=<ids with commas>"""

    def get(self, request, slug, project_id):
        project = work_items.project_of(self.access, project_id)
        work_items.require_read(self.access, project)
        return Response(values(self.access, project, request.query_params.get("work_items")), status=status.HTTP_200_OK)
