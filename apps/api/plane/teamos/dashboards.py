# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Dashboards made of widgets (teamos_dashboard, teamos_widget).

Any member of a workspace makes dashboards of their own, as many as they need (MAX_DASHBOARDS), keeps one private
or shares it, and arranges its widgets: their order, width and height. A shared dashboard
shows each person their own figures (widgets.py), so sharing one shares how it is laid out, never what the viewer
may not read.

A dashboard counts one project, picked first when it is made (and changed later in its settings), or all the
projects of whoever is looking: its widgets count that project and do not pick their own. A member picks a project
they are in.

A new dashboard starts empty, from a template (dashboard_templates.py) or as a copy of a dashboard the member
sees, whose widgets it copies; either way it is then theirs to change.

Who (ADR 0041, 0045): a dashboard is seen by its owner and, when it is shared, by the members of its project. A
shared dashboard of no project, which counts across projects (the company's goals, say), is seen by everyone in
the workspace. The instance admin sees every shared dashboard. Its owner changes
it; an admin of the workspace may change or delete a shared one too, so a dashboard whose owner has left can
still be kept. Dashboards are not in the audit trail: like saved filters, they are people's own views and change
none of the company's data.
"""

import uuid

from django.db import transaction
from django.db.models import Count, Max, Q
from rest_framework import status
from rest_framework.response import Response

from . import dashboard_templates, kpi_measures, widget_fields, widget_items, widgets
from . import goals, kpi_widgets, sprint_widgets  # noqa: F401  (add the KPI, Goals and sprint kinds to widgets.KINDS)
from .errors import TeamosError, describe
from .field_values import person_name
from .models import Dashboard, Field, Widget
from .models.dashboards import HEIGHTS, WIDTHS, Sharing
from .views import WorkspaceEndpoint
from .work_tasks import a_text, invalid

NAME_LIMIT, DESCRIPTION_LIMIT, TITLE_LIMIT = 120, 2000, 120
MAX_DASHBOARDS, MAX_WIDGETS = 50, 40
NO_WIDGET = "This dashboard has no such widget: it may have been removed. Reload the page."
NOT_FOUND = (
    "There is no such dashboard, or it is not shared with you: a shared dashboard is seen by the members of its "
    "project, and one of no project by everyone in the workspace. It may also have been deleted or made private."
)
NOT_YOURS = (
    "You may not change this dashboard: only its owner changes it, or an admin of the workspace when it is shared."
)
ADMINS_ONLY = "You may not add or change dashboards: only an admin of the workspace does. You read them."
EVERYONE_BY_ADMINS = "You may not make this dashboard count everyone's work items: only an admin of the workspace does."
SHARING_WORDS = {
    Sharing.PRIVATE: "Only me",
    Sharing.WORKSPACE: "The members of its project; with no project, everyone in the workspace",
}


# ---- who sees and changes what ----------------------------------------------------------------------
def seen_by(access):
    return (
        Dashboard.objects.select_related("project")
        .filter(workspace=access.workspace)
        .filter(Q(owner=access.user) | shared_with(access))
    )


def shared_with(access):
    """The shared dashboards someone sees beside their own: the instance admin every one, anyone else those of
    the projects they are a member of and those of no project, which are for everyone in the workspace (ADR 0045)."""
    shared = Q(sharing=Sharing.WORKSPACE)
    if access.edits_chart:
        return shared
    mine = widgets.visible_projects(access.user, access.workspace).values("id")
    return shared & (Q(project__isnull=True) | Q(project_id__in=mine))


def may_edit(access, dashboard):
    """Its owner, or an admin of the workspace when it is shared; nobody who only reads (ADR 0021)."""
    if access.reads_only:
        return False
    return dashboard.owner_id == access.user.id or (dashboard.sharing == Sharing.WORKSPACE and access.is_admin)


def require_adder(access):
    if access.reads_only:
        raise TeamosError(ADMINS_ONLY, code="not_allowed", status=403)


def dashboard_of(access, dashboard_id, edit=False):
    dashboard = seen_by(access).select_related("owner").filter(id=dashboard_id).first()
    if dashboard is None:
        raise TeamosError(NOT_FOUND, code="not_found", status=404)
    if edit and not may_edit(access, dashboard):
        require_adder(access)
        raise TeamosError(NOT_YOURS, code="not_allowed", status=403)
    return dashboard


def widget_of(dashboard, widget_id):
    widget = dashboard.widgets.filter(id=widget_id).first()
    if widget is None:
        raise TeamosError(NO_WIDGET, code="not_found", status=404)
    return widget


# ---- shapes -----------------------------------------------------------------------------------------
def widget_dict(widget):
    kind = widgets.KINDS.get(widget.kind)
    return {
        "id": widget.id,
        "kind": widget.kind,
        "kind_label": kind.label if kind else widget.kind,
        "title": widget.title,
        "config": widget.config,
        "position": widget.position,
        "width": widget.width,
        "height": widget.height,
        "updated_at": widget.updated_at,
    }


HIDDEN_PROJECT = {"hidden": True}


def visible_project_ids(access):
    return set(widgets.visible_projects(access.user, access.workspace).values_list("id", flat=True))


def project_dict(project, visible_ids):
    """The dashboard's project, named only to a viewer who is in it: to anyone else it is counted, never named
    (ADR 0010), so they get {"hidden": true}."""
    if project is None:
        return None
    if project.id not in visible_ids:
        return dict(HIDDEN_PROJECT)
    return {"id": project.id, "name": project.name, "identifier": project.identifier}


def dashboard_dict(access, dashboard, with_widgets=False, widget_count=None, visible_ids=None):
    if visible_ids is None and dashboard.project_id:
        visible_ids = visible_project_ids(access)
    out = {
        "id": dashboard.id,
        "name": dashboard.name,
        "description": dashboard.description or "",
        "sharing": dashboard.sharing,
        "project": project_dict(dashboard.project, visible_ids or set()),
        "time": {"start": dashboard.time_start, "end": dashboard.time_end} if dashboard.time_start else None,
        "counts_everyone": dashboard.counts_everyone,
        "owner": {"id": dashboard.owner_id, "name": person_name(dashboard.owner)} if dashboard.owner else None,
        "mine": dashboard.owner_id == access.user.id,
        "can_edit": may_edit(access, dashboard),
        "created_at": dashboard.created_at,
        "updated_at": dashboard.updated_at,
    }
    if with_widgets:
        rows = list(dashboard.widgets.order_by("position", "created_at"))
        out["widgets"] = [widget_dict(row) for row in rows]
        out["widget_count"] = len(rows)
        # The fields its times may run between: only for someone in its project (ADR 0010).
        seen = dashboard.project_id in (visible_ids or set())
        out["time_fields"] = time_fields(dashboard.project) if seen else []
    else:
        out["widget_count"] = widget_count if widget_count is not None else dashboard.widgets.count()
    return out


def fields_of(access, dashboard):
    """The fields a dashboard's widgets may count by and ask conditions of: those its project's templates ask for
    and its work items carry, or with no project the workspace's fields in use. None of a project the person
    looking is not in (ADR 0010)."""
    if dashboard.project_id is None:
        return list(Field.objects.filter(workspace=access.workspace, retired_at__isnull=True))
    if dashboard.project_id not in visible_project_ids(access):
        return []
    return list(kpi_measures.fields_by_key(dashboard.project).values())


def conditions_of(access, dashboard, fields):
    """What a dashboard's widgets may ask conditions of: its fields, then the states and the labels of its project,
    or with no project of the projects the person looking is in."""
    mine = visible_project_ids(access)
    projects = mine if dashboard.project_id is None else mine & {dashboard.project_id}
    return widget_fields.described(fields) + widget_fields.described_of_plane(projects)


def editor_choices(access, dashboard=None):
    """What the dashboard and widget editors offer: the kinds, sizes, sharing, the filters' choices, and the
    projects the person looking is a member of, for the dashboard's project. For one dashboard, also what its
    widgets may ask conditions of (conditions_of), and the kinds offer its fields alone to count by."""
    fields = fields_of(access, dashboard) if dashboard is not None else None
    return {
        "kinds": widgets.kinds_list(access.workspace, None if fields is None else {f.key for f in fields}),
        "fields": [] if dashboard is None else conditions_of(access, dashboard, fields),
        "widths": list(WIDTHS),
        "heights": list(HEIGHTS),
        "sharing": [{"id": key, "label": label} for key, label in SHARING_WORDS.items()],
        "projects": [
            {"id": p.id, "name": p.name, "identifier": p.identifier}
            for p in widgets.visible_projects(access.user, access.workspace)
        ],
        "may_count_everyone": access.sees_everyone,
        **widgets.choices(),
    }


# ---- checks -----------------------------------------------------------------------------------------
def as_object(body, what="Send it as a JSON object."):
    if not isinstance(body, dict):
        raise invalid(None, what)
    return body


def dashboard_name(access, body, current=None):
    name = a_text(body, "name", "The dashboard's name", NAME_LIMIT, required=True)
    owner = current.owner if current is not None else access.user
    taken = Dashboard.objects.filter(workspace=access.workspace, owner=owner, name__iexact=name)
    if current is not None:
        taken = taken.exclude(id=current.id)
    if taken.exists():
        whose = "You already have" if owner == access.user else "Its owner already has"
        raise invalid("name", f'{whose} a dashboard called "{name}".', status=409, code="taken")
    return name


def project_of(access, body, current=None):
    """The dashboard's project, checked: one the person is a member of, or none (null): all the projects of
    whoever is looking. A dashboard's current project is kept as it is, even by an admin who is not in it."""
    value = body.get("project")
    if value in (None, ""):
        return None
    try:
        project_id = uuid.UUID(str(value))
    except ValueError:
        raise invalid("project", "Project: the id of a project you are a member of, or null for all of them.") from None
    if current is not None and current.project_id == project_id:
        return current.project
    project = widgets.visible_projects(access.user, access.workspace).filter(id=project_id).first()
    if project is None:
        raise invalid(
            "project",
            "Project: choose one of your projects. This one is not in the workspace, is archived, or you are not a "
            "member of it.",
        )
    return project


def time_fields(project):
    """The date and time fields of a project, which a dashboard's times may run between."""
    if project is None:
        return []
    found = [f for f in kpi_measures.fields_by_key(project).values() if f.type == "datetime"]
    return [{"key": f.key, "label": f.label} for f in sorted(found, key=lambda f: f.label.lower())]


def time_of(body, project):
    """(start, end): the keys of the two fields a dashboard's times run between, or ("", "") for the time its
    work items spent in progress (null)."""
    value = body.get("time")
    if value in (None, ""):
        return "", ""
    if project is None:
        raise invalid("time", "Time: choose the dashboard's project first; the two fields are fields of it.")
    keys = {f["key"] for f in time_fields(project)}
    start, end = (value.get("start"), value.get("end")) if isinstance(value, dict) else (None, None)
    if start not in keys or end not in keys:
        raise invalid("time", "Time: choose two date and time fields of the dashboard's project, a start and an end.")
    if start == end:
        raise invalid("time", "Time: the start and the end are two different fields.")
    return start, end


def everyone_of(access, body, project, current=False):
    """Whether the dashboard counts everyone's work items for its viewers (ADR 0047), checked: an admin turns it on,
    for a dashboard of one project; whoever may change the dashboard turns it off."""
    value = body.get("counts_everyone", False)
    if not isinstance(value, bool):
        raise invalid("counts_everyone", "Count everyone's work items: true or false.")
    if value and not current and not access.sees_everyone:
        raise TeamosError(EVERYONE_BY_ADMINS, code="not_allowed", status=403)
    if value and project is None:
        raise invalid("counts_everyone", "Count everyone's work items: choose the dashboard's project first.")
    return value


def sharing_of(body, default=Sharing.PRIVATE):
    value = body.get("sharing", default)
    if value not in Sharing.values:
        raise invalid("sharing", f"Sharing: choose {' or '.join(Sharing.values)}.")
    return value


def size_of(body, key, allowed, default, what):
    value = body.get(key, default)
    if isinstance(value, bool) or value not in allowed:
        raise invalid(key, f"{what}: choose {', '.join(str(v) for v in allowed)}.")
    return value


def widget_title(body, required=True):
    return a_text(body, "title", "The widget's title", TITLE_LIMIT, required=required)


def widget_config(access, kind, body):
    config = body.get("config")
    if config is None:
        config = {}
    if not isinstance(config, dict):
        raise invalid("config", "A widget's settings are a JSON object.")
    return kind.clean(access.workspace, config)


# ---- dashboards -------------------------------------------------------------------------------------
def list_dashboards(access):
    rows = seen_by(access).select_related("owner").annotate(count=Count("widgets"))
    mine = [row for row in rows if row.owner_id == access.user.id]
    shared = [row for row in rows if row.owner_id != access.user.id]
    order = lambda row: row.name.lower()  # noqa: E731
    visible_ids = visible_project_ids(access)
    return {
        "dashboards": [
            dashboard_dict(access, row, widget_count=row.count, visible_ids=visible_ids)
            for row in sorted(mine, key=order) + sorted(shared, key=order)
        ],
        "templates": dashboard_templates.listed(access),
        "can_add": not access.reads_only,
        **editor_choices(access),
    }


def starting_widgets(access, body):
    """The widgets a new dashboard starts with: a template's, a copy of another dashboard's, or none."""
    template, source = body.get("template"), body.get("copy_of")
    if template and source:
        raise invalid(None, "Start from a template or from a copy of a dashboard, not both.")
    if template:
        return dashboard_templates.widgets_of(access, template)
    if not source:
        return []
    try:
        source_id = uuid.UUID(str(source))
    except ValueError:
        raise invalid("copy_of", "Copy of: the id of a dashboard you see.") from None
    copied = dashboard_of(access, source_id)
    return [(w.kind, w.title, w.config, w.width, w.height) for w in copied.widgets.order_by("position", "created_at")]


def add_dashboard(access, body):
    require_adder(access)
    as_object(body)
    if Dashboard.objects.filter(workspace=access.workspace, owner=access.user).count() >= MAX_DASHBOARDS:
        raise invalid(None, f"You have {MAX_DASHBOARDS} dashboards: delete one first.")
    name = dashboard_name(access, body)
    description = a_text(body, "description", "What the dashboard is for", DESCRIPTION_LIMIT)
    sharing = sharing_of(body)
    project = project_of(access, body)
    everyone = everyone_of(access, body, project)
    rows = starting_widgets(access, body)
    with transaction.atomic():
        dashboard = Dashboard.objects.create(
            workspace=access.workspace,
            owner=access.user,
            name=name,
            description=description,
            sharing=sharing,
            project=project,
            counts_everyone=everyone,
        )
        Widget.objects.bulk_create(
            Widget(
                workspace=access.workspace,
                dashboard=dashboard,
                kind=kind,
                title=title,
                config=config,
                position=position,
                width=width,
                height=height,
            )
            for position, (kind, title, config, width, height) in enumerate(rows)
        )
    return {"dashboard": dashboard_dict(access, dashboard, with_widgets=True)}


def read_dashboard(access, dashboard_id):
    dashboard = dashboard_of(access, dashboard_id)
    return {
        "dashboard": dashboard_dict(access, dashboard, with_widgets=True),
        "can_add": not access.reads_only,
        **editor_choices(access, dashboard),
    }


def arrange(dashboard, layout):
    """The widgets in the order of the layout, each with its width and height. The layout lists each widget of
    the dashboard once, so an arrangement made on a page that missed a change is refused, not half applied."""
    if not isinstance(layout, list) or not all(isinstance(item, dict) for item in layout):
        raise invalid("layout", "The layout is a list of the widgets, each with its id, width and height.")
    rows = {str(row.id): row for row in dashboard.widgets.all()}
    ids = [str(item.get("id")) for item in layout]
    if sorted(ids) != sorted(rows) or len(set(ids)) != len(ids):
        raise invalid(
            "layout",
            "The dashboard has changed since the page was read (a widget was added or removed): reload the page.",
            status=409,
            code="stale",
        )
    for position, item in enumerate(layout):
        row = rows[str(item["id"])]
        row.position = position
        row.width = size_of(item, "width", WIDTHS, row.width, "Width")
        row.height = size_of(item, "height", HEIGHTS, row.height, "Height")
    Widget.objects.bulk_update(rows.values(), ["position", "width", "height"])


def change_dashboard(access, dashboard_id, body):
    as_object(body, "Send the changes as a JSON object.")
    with transaction.atomic():
        # The lock first, then the row: two changes at once each start from what the other saved.
        Dashboard.objects.select_for_update().filter(id=dashboard_id).first()
        dashboard = dashboard_of(access, dashboard_id, edit=True)
        if "name" in body:
            dashboard.name = dashboard_name(access, body, dashboard)
        if "description" in body:
            dashboard.description = a_text(body, "description", "What the dashboard is for", DESCRIPTION_LIMIT)
        if "sharing" in body:
            if dashboard.owner_id != access.user.id:
                raise TeamosError(
                    "Only the dashboard's owner shares it or makes it private.", code="not_allowed", status=403
                )
            dashboard.sharing = sharing_of(body)
        if "project" in body:
            before = dashboard.project_id
            dashboard.project = project_of(access, body, dashboard)
            if dashboard.project_id != before:  # the two fields were the other project's
                dashboard.time_start, dashboard.time_end = "", ""
                # So was an admin's word that it counts everyone's work items: another project needs an admin's too.
                if dashboard.project_id is None or not access.sees_everyone:
                    dashboard.counts_everyone = False
        if "counts_everyone" in body:
            dashboard.counts_everyone = everyone_of(access, body, dashboard.project, dashboard.counts_everyone)
        if "time" in body:
            dashboard.time_start, dashboard.time_end = time_of(body, dashboard.project)
        if "layout" in body:
            arrange(dashboard, body["layout"])
        dashboard.save()
    return {"dashboard": dashboard_dict(access, dashboard, with_widgets=True)}


def delete_dashboard(access, dashboard_id):
    dashboard = dashboard_of(access, dashboard_id, edit=True)
    name = dashboard.name
    dashboard.delete()
    return {"deleted": True, "done": f'Deleted the dashboard "{name}".'}


# ---- widgets ----------------------------------------------------------------------------------------
def add_widget(access, dashboard_id, body):
    as_object(body)
    with transaction.atomic():
        dashboard = dashboard_of(access, dashboard_id, edit=True)
        Dashboard.objects.select_for_update().filter(id=dashboard.id).first()
        if dashboard.widgets.count() >= MAX_WIDGETS:
            raise invalid(None, f"A dashboard holds up to {MAX_WIDGETS} widgets: remove one first.")
        kind = widgets.kind_of(body.get("kind"))
        last = dashboard.widgets.aggregate(last=Max("position"))["last"]
        widget = Widget.objects.create(
            workspace=access.workspace,
            dashboard=dashboard,
            kind=kind.key,
            title=widget_title(body),
            config=widget_config(access, kind, body),
            position=0 if last is None else last + 1,
            width=size_of(body, "width", WIDTHS, kind.width, "Width"),
            height=size_of(body, "height", HEIGHTS, kind.height, "Height"),
        )
        dashboard.save(update_fields=["updated_at"])
    return {"widget": widget_dict(widget)}


def change_widget(access, dashboard_id, widget_id, body):
    as_object(body, "Send the changes as a JSON object.")
    if "kind" in body:
        raise invalid("kind", "A widget keeps its kind: add a widget of the other kind instead.")
    with transaction.atomic():
        dashboard = dashboard_of(access, dashboard_id, edit=True)
        widget = widget_of(dashboard, widget_id)
        if "title" in body:
            widget.title = widget_title(body)
        if "config" in body:
            widget.config = widget_config(access, widgets.kind_of(widget.kind), body)
        if "width" in body:
            widget.width = size_of(body, "width", WIDTHS, widget.width, "Width")
        if "height" in body:
            widget.height = size_of(body, "height", HEIGHTS, widget.height, "Height")
        widget.save()
        dashboard.save(update_fields=["updated_at"])
    return {"widget": widget_dict(widget)}


def remove_widget(access, dashboard_id, widget_id):
    with transaction.atomic():
        dashboard = dashboard_of(access, dashboard_id, edit=True)
        widget = widget_of(dashboard, widget_id)
        title = widget.title
        widget.delete()
        dashboard.save(update_fields=["updated_at"])
    return {"deleted": True, "done": f'Removed "{title}".'}


def widget_data(access, dashboard_id, widget_id, look=None):
    return widgets.data(access, widget_of(dashboard_of(access, dashboard_id), widget_id), look)


def dashboard_data(access, dashboard_id, widget_ids=None):
    """The figures of several of a dashboard's widgets (none named: all), under one reading of the caller's access:
    {"data": {widget id: its figures}, "errors": {widget id: why not, as an error answer, with its status}}."""
    dashboard = dashboard_of(access, dashboard_id)
    rows = {str(widget.id): widget for widget in dashboard.widgets.all()}
    out = {"data": {}, "errors": {}}
    for widget_id in rows if widget_ids is None else dict.fromkeys(widget_ids):
        try:
            widget = rows.get(widget_id)
            if widget is None:
                raise TeamosError(NO_WIDGET, code="not_found", status=404)
            out["data"][widget_id] = widgets.data(access, widget)
        except Exception as exc:  # one widget that cannot be counted leaves the others theirs
            code, body, _ = describe(exc)
            out["errors"][widget_id] = {**body, "status": code}
    return out


# ---- the endpoints ----------------------------------------------------------------------------------
class DashboardList(WorkspaceEndpoint):
    """GET, POST /api/teamos/workspaces/<slug>/dashboards/: the dashboards the caller sees (and the templates),
    and a new one, on a project ("project", null: all the viewer's): empty, from a template ("template") or a copy
    of one they see ("copy_of")."""

    def get(self, request, slug):
        return Response(list_dashboards(self.access), status=status.HTTP_200_OK)

    def post(self, request, slug):
        return Response(add_dashboard(self.access, request.data), status=status.HTTP_201_CREATED)


class DashboardDetail(WorkspaceEndpoint):
    """GET, PATCH, DELETE /api/teamos/workspaces/<slug>/dashboards/<id>/: one dashboard with its widgets."""

    def get(self, request, slug, dashboard_id):
        return Response(read_dashboard(self.access, dashboard_id), status=status.HTTP_200_OK)

    def patch(self, request, slug, dashboard_id):
        return Response(change_dashboard(self.access, dashboard_id, request.data), status=status.HTTP_200_OK)

    def delete(self, request, slug, dashboard_id):
        return Response(delete_dashboard(self.access, dashboard_id), status=status.HTTP_200_OK)


def widget_items_of(access, dashboard_id, widget_id, look, element):
    widget = widget_of(dashboard_of(access, dashboard_id), widget_id)
    return widget_items.behind(access, widget, look, element)


class WidgetItems(WorkspaceEndpoint):
    """GET …/dashboards/<id>/widgets/<widget_id>/items/: the work items behind one figure of the widget, for the
    caller: ?bar=<a bar's id> of a bar chart, ?point=<its place from 0> of a line chart, both of a checklist's
    cell (its row's field and its column's place), nothing of a number. The
    look the page is on (?period=…) goes with it, as for …/data/."""

    def get(self, request, slug, dashboard_id, widget_id):
        asked = request.query_params
        look = {key: asked[key] for key in widgets.LOOKS if key in asked}
        element = {key: asked[key] for key in ("bar", "point") if key in asked}
        answer = widget_items_of(self.access, dashboard_id, widget_id, look, element)
        return Response(answer, status=status.HTTP_200_OK)


class WidgetList(WorkspaceEndpoint):
    """POST /api/teamos/workspaces/<slug>/dashboards/<id>/widgets/: a new widget, at the end."""

    def post(self, request, slug, dashboard_id):
        return Response(add_widget(self.access, dashboard_id, request.data), status=status.HTTP_201_CREATED)


class WidgetDetail(WorkspaceEndpoint):
    """PATCH, DELETE /api/teamos/workspaces/<slug>/dashboards/<id>/widgets/<widget_id>/."""

    def patch(self, request, slug, dashboard_id, widget_id):
        answer = change_widget(self.access, dashboard_id, widget_id, request.data)
        return Response(answer, status=status.HTTP_200_OK)

    def delete(self, request, slug, dashboard_id, widget_id):
        return Response(remove_widget(self.access, dashboard_id, widget_id), status=status.HTTP_200_OK)


class WidgetData(WorkspaceEndpoint):
    """GET /api/teamos/workspaces/<slug>/dashboards/<id>/widgets/<widget_id>/data/: its figures, for the caller;
    ?period= (and ?quarter_a=, ?quarter_b= for the sprints) counts another stretch of time than the widget's own,
    for this look only."""

    def get(self, request, slug, dashboard_id, widget_id):
        look = {key: request.query_params[key] for key in widgets.LOOKS if key in request.query_params}
        return Response(widget_data(self.access, dashboard_id, widget_id, look), status=status.HTTP_200_OK)


class DashboardData(WorkspaceEndpoint):
    """GET /api/teamos/workspaces/<slug>/dashboards/<id>/data/?widgets=<id>,<id>: the figures of these widgets (none
    named: all of them) in one answer, for the caller."""

    def get(self, request, slug, dashboard_id):
        asked = request.query_params.get("widgets")
        ids = [widget_id for widget_id in asked.split(",") if widget_id] if asked is not None else None
        return Response(dashboard_data(self.access, dashboard_id, ids), status=status.HTTP_200_OK)
