# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""A workspace's setup as one JSON document: what a company set up, to keep in a file and bring back on a clean
database or into another installation (manage.py teamos_setup export | import).

    projects    of the rest: identifier, name, description, their states and the labels the templates use
    states      states by themselves, each naming its project: what a project's States page exports and imports
    fields      the workspace's fields: key, label, type, help text, options
    templates   the work item templates of each project, with their fields
    dashboards  every dashboard with its widgets
    hooks       each project's hooks: what they read and where each part goes

Nothing in it is a record or a secret: no work item, no person, no mark, and of a hook neither its secret nor its
signing key nor its credentials. Things are named, not numbered: a project by its identifier, a field by its
key, a state, a label and a role by name, a person by email, so the document means the same in any database.

applied() adds what is missing and changes nothing that is there: a project by its identifier, a field by its
key, a state, a template and a hook by name in their project, a dashboard by name among the importer's. So it can be run
twice. Each thing is made as its own page makes it (the same checks, the same audit trail), by the person the
import runs as; one that cannot be made is left out and the answer says why. An imported hook keeps its address
and has a secret nobody was shown: an admin replaces it on the Hooks page to get one, and gives back its key or
credentials there.
"""

import uuid

from django.db import transaction
from django.db.models import F, Max
from django.db.models.functions import Lower
from django.utils import timezone

from rest_framework import status
from rest_framework.response import Response

from . import dashboards, intake_hooks, kpi_measures, kpis, structure, widgets, work_item_templates, work_items
from .errors import TeamosError
from .models import (
    Dashboard,
    Department,
    Field,
    FieldOption,
    IntakeHook,
    Kpi,
    KpiGoal,
    KpiGroup,
    KpiGroupDepartment,
    Level,
    Role,
    RoleKpi,
    Widget,
    WorkItemTemplate,
    WorkItemTemplateField,
)
from .models.dashboards import HEIGHTS, WIDTHS
from .models.intake import HookAdapter
from .permissions import workspace_today
from .plane import Label, Project, State, User, create_project
from .rolemap import LEVEL_NAME_LIMIT, PERMISSIONS, RoleMap
from .views import WorkspaceEndpoint

VERSION = 1
# The org structure, then what is set up in projects, then the goals, which name roles and projects.
ORG = ("departments", "levels", "roles")
GOALS = ("company_goals", "department_goals", "goals")
KINDS = (*ORG, "projects", "states", "fields", "templates", "dashboards", "hooks", *GOALS)
SETTINGS = (*PERMISSIONS, "assign_scope", "visibility_scope")
HOOK_KEYS = ("mode", "match_key", "adapter", "records_path", "signature", "pull")
STATE_NAME_LIMIT = 255  # Plane's own
STATE_COLOR = "#60646C"  # for a state the file gives no colour


# ---- export -----------------------------------------------------------------------------------------
def live(rows):
    return rows.filter(deleted_at__isnull=True)


def template_out(template):
    uses = WorkItemTemplateField.objects.filter(template=template).select_related("field").order_by("position")
    return {
        "project": template.project.identifier,
        "name": template.name,
        "about": template.about,
        "is_default": template.is_default,
        "title": template.title,
        "description_html": template.description_html,
        "state": template.state.name if template.state else None,
        "priority": template.priority,
        "labels": sorted(template.labels.values_list("name", flat=True)),
        "assignees": sorted(template.assignees.values_list("email", flat=True)),
        "assignee_roles": sorted(template.assignee_roles.values_list("name", flat=True)),
        "assignee_required": template.assignee_required,
        "fields": [{"key": use.field.key, "required": use.required} for use in uses],
    }


def dashboard_out(dashboard):
    return {
        "name": dashboard.name,
        "description": dashboard.description,
        "sharing": dashboard.sharing,
        "project": dashboard.project.identifier if dashboard.project else None,
        "time_start": dashboard.time_start,
        "time_end": dashboard.time_end,
        "counts_everyone": dashboard.counts_everyone,
        "widgets": [
            {
                "kind": w.kind,
                "title": w.title,
                # Which projects a widget counts is its dashboard's.
                "config": {k: v for k, v in (w.config or {}).items() if k != "projects"},
                "width": w.width,
                "height": w.height,
            }
            for w in dashboard.widgets.order_by("position", "created_at")
        ],
    }


def hook_out(hook):
    template = hook.template if hook.template and hook.template.deleted_at is None else None
    return {
        # Its address is made of its id: kept, so whoever sends to the hook sends to the same place.
        "id": str(hook.id),
        "project": hook.project.identifier,
        "name": hook.name,
        "about": hook.about,
        "template": template.name if template else None,
        "mapping": hook.mapping,
        "paused": hook.paused,
        **{key: getattr(hook, key) for key in HOOK_KEYS},
        # Not the key or the credentials themselves: only that the hook had them, so the import can say so.
        "had_signing_key": bool(hook.signing_key),
        "had_credentials": bool(hook.credentials),
    }


def fields_out(fields):
    return [
        {
            "key": field.key,
            "label": field.label,
            "type": field.type,
            "help_text": field.help_text,
            "options": [o.label for o in field.options.filter(retired_at__isnull=True).order_by("position")],
        }
        for field in fields.order_by("key")
    ]


def state_out(state):
    return {"name": state.name, "group": state.group, "color": state.color, "default": state.default}


def states_of(project):
    """A project's states in the five groups a company orders, as its States page lists them. Triage is Plane's
    own state of every project and is in no file."""
    return live(State.objects.filter(project=project, group__in=widgets.GROUPS)).order_by("sequence")


def a_file(**parts):
    return {"teamos_setup": VERSION, "exported_at": timezone.now().isoformat(timespec="seconds"), **parts}


def templates_with_fields(templates):
    """{fields, templates}: these templates, and the fields they use."""
    used = WorkItemTemplateField.objects.filter(template__in=templates).values("field_id")
    return {
        "fields": fields_out(Field.objects.filter(id__in=used, retired_at__isnull=True)),
        "templates": [template_out(t) for t in templates],
    }


def templates_file(access, project):
    """What the Templates page of a project exports: its templates and their fields."""
    work_item_templates.require_edit(access, project)
    templates = list(work_item_templates.templates_of(project).select_related("project", "state"))
    return a_file(**templates_with_fields(templates))


def require_states(access, project):
    """Who exports and imports a project's states: an admin of the project, who adds one on Plane's States page,
    or an admin of the workspace."""
    if not work_item_templates.can_edit(access, project):
        raise TeamosError(
            f"Only an admin of the {project.name} project, or of the workspace, exports and imports its states.",
            code="not_allowed",
            status=403,
        )


def states_file(access, project):
    """What the States page of a project exports: its states, in their order."""
    require_states(access, project)
    return a_file(states=[{"project": project.identifier, **state_out(s)} for s in states_of(project)])


def hooks_file(access, project):
    """What the Hooks page of a project exports: its hooks, with the templates they fill and those templates'
    fields, so a hook comes back with what it needs."""
    intake_hooks.require_admin(access, project)
    hooks = list(intake_hooks.hooks_of(project).select_related("project", "template"))
    templates = {h.template_id: h.template for h in hooks if h.template and h.template.deleted_at is None}
    templates = sorted(templates.values(), key=lambda t: t.name.lower())
    return a_file(**templates_with_fields(templates), hooks=[hook_out(h) for h in hooks])


def dashboard_file(access, dashboard_id):
    """What a dashboard's page exports: that dashboard, with its widgets."""
    return a_file(dashboards=[dashboard_out(dashboards.dashboard_of(access, dashboard_id))])


def settings_out(row):
    """The permissions and scopes a level or a role sets (none: automatic), its named departments by name."""
    return {
        **{key: getattr(row, key) for key in SETTINGS},
        "assign_departments": sorted(
            row.assign_departments.filter(retired_at__isnull=True).values_list("name", flat=True)
        ),
    }


def org_out(workspace):
    """{departments, levels, roles}: the org structure without its people. A role comes after the one it reports
    to, so the file can be read from the top."""
    active = {"workspace": workspace, "retired_at__isnull": True}
    roles = list(Role.objects.filter(**active).select_related("department", "level", "reports_to_role"))
    placed, ordered = set(), []
    while len(ordered) < len(roles):
        ready = [
            r
            for r in roles
            if r.id not in placed
            and (r.reports_to_role_id in placed or not r.reports_to_role_id or r.reports_to_role.retired_at)
        ]
        ready = ready or [r for r in roles if r.id not in placed]  # a loop cannot be: the role map refuses one
        for role in sorted(ready, key=lambda r: (r.level.rank, r.name.lower())):
            placed.add(role.id)
            ordered.append(role)
    return {
        "departments": [
            {"name": d.name, "lead_role": d.lead_role.name if d.lead_role and not d.lead_role.retired_at else None}
            for d in Department.objects.filter(**active).select_related("lead_role").order_by(Lower("name"))
        ],
        "levels": [
            {"name": level.name, "rank": level.rank, **settings_out(level)}
            for level in Level.objects.filter(**active).order_by("rank")
        ],
        "roles": [
            {
                "name": role.name,
                "description": role.description,
                "department": role.department.name,
                "level": role.level.name,
                "reports_to": role.reports_to_role.name
                if role.reports_to_role and not role.reports_to_role.retired_at
                else None,
                "active": role.deactivated_at is None,
                **settings_out(role),
            }
            for role in ordered
        ],
    }


def goals_out(workspace):
    """{company_goals, department_goals, goals}: the company's goals, the department goals under them, and every
    quarter's goals of each role with its weight on the role's form. No mark, and no goal of one person."""
    active = {"workspace": workspace, "retired_at__isnull": True}
    groups = KpiGroup.objects.filter(**active, goal__retired_at__isnull=True).select_related("goal")
    of = {}
    for group_id, name in KpiGroupDepartment.objects.filter(
        workspace=workspace, department__retired_at__isnull=True
    ).values_list("group_id", "department__name"):
        of.setdefault(group_id, []).append(name)
    form = {row.kpi_id: row for row in RoleKpi.objects.filter(workspace=workspace)}
    goals = (
        Kpi.objects.filter(**active, person__isnull=True, role__retired_at__isnull=True, group__in=groups)
        .exclude(role__isnull=True)
        .select_related("role", "group", "project")
    )
    return {
        "company_goals": [
            {"name": g.name, "description": g.description, "target_date": g.target_date}
            for g in KpiGoal.objects.filter(**active).order_by(Lower("name"))
        ],
        "department_goals": [
            {"name": g.name, "company_goal": g.goal.name, "departments": sorted(of.get(g.id, []))}
            for g in groups.order_by(Lower("name"))
        ],
        "goals": [
            {
                "name": k.name,
                "role": k.role.name,
                "department_goal": k.group.name,
                "year": k.year,
                "quarter": k.quarter,
                "description": k.description,
                "target": k.target,
                "project": k.project.identifier if k.project and k.measure else None,
                "measure": k.measure if k.project else None,
                # On the role's form with this weight, in this place; none: not on the form.
                "weight": form[k.id].weight if k.id in form else None,
                "position": form[k.id].position if k.id in form else None,
            }
            for k in sorted(
                goals,
                key=lambda k: (
                    k.year,
                    k.quarter,
                    k.role.name.lower(),
                    form[k.id].position if k.id in form else 999,
                    k.name.lower(),
                ),
            )
        ],
    }


def org_file(access):
    """What the Org structure page exports: its departments, levels and roles."""
    access.require_chart_editor()
    return a_file(**org_out(access.workspace))


def goals_file(access):
    """What the Goals page exports: the company's goals, the department goals and every quarter's goals of a role."""
    kpis.seat_of(access).require_library()
    return a_file(**goals_out(access.workspace))


def exported(workspace):
    """The workspace's setup, as the document the module's docstring describes."""
    templates = list(
        WorkItemTemplate.objects.filter(workspace=workspace, deleted_at__isnull=True)
        .select_related("project", "state")
        .order_by("project__identifier", Lower("name"))
    )
    boards = list(
        Dashboard.objects.filter(workspace=workspace).select_related("project").order_by(Lower("name"), "created_at")
    )
    hooks = list(
        IntakeHook.objects.filter(workspace=workspace)
        .select_related("project", "template")
        .order_by("project__identifier", Lower("name"))
    )
    used = {t.project_id for t in templates} | {h.project_id for h in hooks} | {b.project_id for b in boards}
    labels = {}
    for template in templates:
        for label in template.labels.all():
            labels.setdefault(template.project_id, {})[label.name] = label.color
    projects = live(Project.objects.filter(workspace=workspace, id__in=used - {None})).order_by("identifier")
    return a_file(
        **org_out(workspace),
        **goals_out(workspace),
        projects=[
            {
                "identifier": project.identifier,
                "name": project.name,
                "description": project.description or "",
                "network": project.network,
                "cycle_view": project.cycle_view,
                "module_view": project.module_view,
                "states": [state_out(s) for s in states_of(project)],
                "labels": [{"name": n, "color": c} for n, c in sorted(labels.get(project.id, {}).items())],
            }
            for project in projects
        ],
        fields=fields_out(Field.objects.filter(workspace=workspace, retired_at__isnull=True)),
        templates=[template_out(t) for t in templates],
        dashboards=[dashboard_out(b) for b in boards],
        hooks=[hook_out(h) for h in hooks],
    )


# ---- import -----------------------------------------------------------------------------------------
def why(error):
    return str(error.detail) if isinstance(error, TeamosError) else str(error)


def a_uuid(value):
    try:
        return uuid.UUID(str(value))
    except ValueError:
        return None


class Skipped(Exception):
    """This one thing is left out; the import says why and goes on."""


class Import:
    def __init__(self, access, document, into=None):
        """into: the project every template and hook of the file goes to, whichever project it was of (a page of
        that project imports); none: each goes to the project it names."""
        self.access, self.workspace, self.user = access, access.workspace, access.user
        self.document, self.into = document, into
        self.made = dict.fromkeys(KINDS, 0)
        self.already = dict.fromkeys(KINDS, 0)
        self.notes = []
        # Which role leads each department in the file, and the goals it put on each role's form of a quarter.
        self.leads = {
            str(d.get("name") or "").lower(): str(d.get("lead_role") or "").lower()
            for d in document.get("departments") or []
            if isinstance(d, dict)
        }
        self.forms = {}

    # -- the org structure, as the Org structure page adds a department, a level and a role
    def rolemap(self):
        """The role map as it is now: each thing added changes what the next may be."""
        self.access.rolemap = RoleMap.load(self.workspace.id, workspace_today(self.workspace))
        self.access.__dict__.pop("kpi_seat", None)
        return self.access.rolemap

    def chart(self, action, kind, row, summary):
        self.access.record("chart", action, kind, row.id, f"{summary}, from a setup file")

    def settings_of(self, row, rolemap, said):
        """A level's or a role's settings in the file, checked as the page checks them."""
        body = {key: row[key] for key in SETTINGS if key in row}
        names = [str(n).lower() for n in row.get("assign_departments") or []]
        found = [d["id"] for d in rolemap.departments.values() if d["name"].lower() in names]
        if len(found) < len(names):
            self.notes.append(f"{said} names a department to assign to that is not in the org chart: it was dropped.")
        return structure.permission_fields({**body, "assign_departments": [str(i) for i in found]}, rolemap)

    def a_department(self, row):
        name = structure.name_in(row, "name", structure.DEPARTMENT_NAME_LIMIT, "department")
        if structure.taken(Department, name, workspace=self.workspace):
            return False
        department = Department.objects.create(workspace=self.workspace, name=name)
        self.chart("department_added", "department", department, f'Added the department "{name}"')
        return True

    def a_level(self, row):
        name = structure.name_in(row, "name", LEVEL_NAME_LIMIT, "level")
        if structure.taken(Level, name, workspace=self.workspace):
            return False
        rolemap = self.rolemap()
        count, rank = len(rolemap.levels), row.get("rank")
        position = (
            min(rank, count + 1) if isinstance(rank, int) and not isinstance(rank, bool) and rank >= 1 else count + 1
        )
        fields = self.settings_of(row, rolemap, f'The level "{name}"')
        Level.objects.filter(workspace=self.workspace, retired_at__isnull=True, rank__gte=position).update(
            rank=F("rank") + 1
        )
        level = Level(workspace=self.workspace, name=name, rank=position)
        structure.save_permissions(level, fields)
        self.chart("level_added", "level", level, f'Added the level "{name}" at position {position}')
        return True

    def a_role(self, row):
        name = structure.name_in(row, "name", structure.ROLE_NAME_LIMIT, "role")
        if Role.objects.filter(workspace=self.workspace, retired_at__isnull=True, name__iexact=name).exists():
            return False
        rolemap = self.rolemap()

        def named(rows, key, what):
            wanted = str(row.get(key) or "").lower()
            found = next((r for r in rows.values() if r["name"].lower() == wanted), None)
            if found is None:
                raise Skipped(f'{what}, "{row.get(key)}", is not in the org chart')
            return found

        department = named(rolemap.departments, "department", "its department")
        level = named(rolemap.levels, "level", "its level")
        above = named(rolemap.roles, "reports_to", "the role it reports to") if row.get("reports_to") else None
        structure.rule(rolemap.check_reports_to, None, level["id"], above["id"] if above else None)
        role = Role(
            workspace=self.workspace,
            name=name,
            description=structure.description_in(row),
            department_id=department["id"],
            level_id=level["id"],
            reports_to_role_id=above["id"] if above else None,
            deactivated_at=None if row.get("active", True) else timezone.now(),
        )
        structure.save_permissions(role, self.settings_of(row, rolemap, f'The role "{name}"'))
        # Its department's lead where the file says so; as on the page, a department's first role leads it.
        first = department["lead_role_id"] is None and not any(
            r["department_id"] == department["id"] for r in rolemap.roles.values()
        )
        if self.leads.get(department["name"].lower()) == name.lower() or first:
            Department.objects.filter(id=department["id"]).update(lead_role=role, updated_at=timezone.now())
        reporting = f'"{above["name"]}"' if above else "no one"
        self.chart(
            "role_added",
            "role",
            role,
            f'Added the role "{name}" in "{department["name"]}" on the level "{level["name"]}", reporting to '
            f"{reporting}",
        )
        return True

    # -- goals, as the Goals page adds a company goal, a department goal and a goal of a role
    def goal_note(self, action, kind, row, summary):
        self.access.record("settings", action, kind, row.id, f"{summary}, from a setup file")

    def a_company_goal(self, row):
        name = structure.name_in(row, "name", kpis.NAME_LIMIT, "company goal")
        if KpiGoal.objects.filter(workspace=self.workspace, retired_at__isnull=True, name__iexact=name).exists():
            return False
        goal = KpiGoal.objects.create(
            workspace=self.workspace,
            name=name,
            description=kpis.text_in(row, "description", "The description", kpis.TEXT_LIMIT),
            target_date=structure.date_in(row, "target_date", "Target date: a date as 2026-12-31, or nothing."),
        )
        self.goal_note("kpi_goal_added", "kpi_goal", goal, f'Added the company goal "{name}"')
        return True

    def a_department_goal(self, row):
        name = structure.name_in(row, "name", kpis.NAME_LIMIT, "department goal")
        active = {"workspace": self.workspace, "retired_at__isnull": True}
        if KpiGroup.objects.filter(**active, name__iexact=name).exists():
            return False
        goal = KpiGoal.objects.filter(**active, name__iexact=str(row.get("company_goal") or "")).first()
        if goal is None:
            raise Skipped(f'its company goal, "{row.get("company_goal")}", is not in the workspace')
        names = [str(n).lower() for n in row.get("departments") or []]
        found = [d["id"] for d in self.access.rolemap.departments.values() if d["name"].lower() in names]
        if len(found) < len(names):
            if not found:
                raise Skipped("none of the departments it is for is in the org chart")
            self.notes.append(f'The department goal "{name}" lost a department that is not in the org chart.')
        group = KpiGroup.objects.create(workspace=self.workspace, name=name, goal=goal)
        kpis.share(group, found)
        self.goal_note("kpi_group_added", "kpi_group", group, f'Added the department goal "{name}" under "{goal.name}"')
        return True

    def a_goal(self, row):
        name = structure.name_in(row, "name", kpis.NAME_LIMIT, "goal")
        year, quarter = row.get("year"), row.get("quarter")
        if not all(isinstance(n, int) and not isinstance(n, bool) for n in (year, quarter)) or not 1 <= quarter <= 4:
            raise Skipped("it names no quarter: year and quarter, as 2026 and 4")
        wanted = str(row.get("role") or "").lower()
        role = next((r for r in self.access.rolemap.roles.values() if r["name"].lower() == wanted), None)
        if role is None:
            raise Skipped(f'its role, "{row.get("role")}", is not in the org chart')
        active = {"workspace": self.workspace, "retired_at__isnull": True}
        kpi = Kpi.objects.filter(**active, role_id=role["id"], year=year, quarter=quarter, name__iexact=name).first()
        key = (role["id"], role["name"], year, quarter)
        if kpi is not None:
            self.forms.setdefault(key, []).append((row.get("position") or 0, kpi, row.get("weight"), False))
            return False
        group = KpiGroup.objects.filter(**active, name__iexact=str(row.get("department_goal") or "")).first()
        if group is None:
            raise Skipped(f'its department goal, "{row.get("department_goal")}", is not in the workspace')
        kpis.fits(self.access, group, role)
        project, measure = None, None
        if row.get("measure"):
            project = live(Project.objects.filter(workspace=self.workspace, identifier=row.get("project"))).first()
            reason = f'its project, "{row.get("project")}", is not in the workspace'
            try:
                measure = kpi_measures.clean(project, row["measure"]) if project else None
            except TeamosError as error:
                reason = why(error)
            if measure is None:
                self.notes.append(
                    f'The goal "{name}" of {role["name"]}, {kpis.quarter_label(year, quarter)}, is marked by hand: '
                    f"{reason}"
                )
        kpi = Kpi.objects.create(
            workspace=self.workspace,
            name=name,
            group=group,
            role_id=role["id"],
            year=year,
            quarter=quarter,
            description=kpis.text_in(row, "description", "The description", kpis.TEXT_LIMIT),
            target=kpis.text_in(row, "target", "The target", kpis.NAME_LIMIT),
            project=project if measure else None,
            measure=measure,
        )
        self.forms.setdefault(key, []).append((row.get("position") or 0, kpi, row.get("weight"), True))
        self.goal_note(
            "kpi_added",
            "kpi",
            kpi,
            f'Added the goal "{name}" to "{role["name"]}" for {kpis.quarter_label(year, quarter)}',
        )
        return True

    def the_forms(self):
        """Put the goals on their role's form with the weights of the file, where the role has no form of that
        quarter yet: a form that is there is never changed."""
        for (role_id, role, year, quarter), rows in self.forms.items():
            on = [(position, kpi, weight) for position, kpi, weight, _ in rows if kpis.is_weight(weight)]
            if not on or not any(made for *_, made in rows):
                continue
            said = f'The goals of "{role}" for {kpis.quarter_label(year, quarter)}'
            has = kpis.in_quarter(
                RoleKpi.objects.filter(workspace=self.workspace, role_id=role_id), (year, quarter), "kpi__"
            )
            total = sum(weight for _, _, weight in on)
            if has.exists():
                self.notes.append(
                    f"{said} are not on its form: the role has a form of that quarter, set it on the Goals page."
                )
                continue
            RoleKpi.objects.bulk_create(
                RoleKpi(workspace=self.workspace, role_id=role_id, kpi=kpi, weight=weight, position=n)
                for n, (_, kpi, weight) in enumerate(sorted(on, key=lambda r: r[0]))
            )
            if total != 100:  # as it was where the file came from: an archived goal keeps its share
                self.notes.append(
                    f"{said} are on its form as they were, {total}% in all: complete it on the Goals page."
                )

    def each(self, kind, what, make):
        """Make each row of a kind in its own savepoint: one refused leaves the others."""
        for row in self.document.get(kind) or []:
            try:
                if not isinstance(row, dict):
                    raise Skipped("it is not an object")
                with transaction.atomic():
                    done = make(row)
                (self.made if done else self.already)[kind] += 1
            except (Skipped, TeamosError) as error:
                name = what(row) if isinstance(row, dict) else f"One of the {kind}"
                self.notes.append(f"{name} was left out: {why(error)}")

    def project(self, identifier, what="its project"):
        if self.into is not None:
            return self.into
        return self.project_named(identifier, what)

    def project_named(self, identifier, what="its project"):
        found = live(Project.objects.filter(workspace=self.workspace, identifier=identifier)).first()
        if found is None:
            raise Skipped(f'{what}, "{identifier}", is not in the workspace')
        return found

    # -- projects, with their states and labels
    def a_project(self, row):
        identifier = str(row.get("identifier") or "").strip().upper()
        if not identifier:
            raise Skipped("it has no identifier")
        project = live(Project.objects.filter(workspace=self.workspace, identifier=identifier)).first()
        made = project is None
        if made:
            data = {"name": row.get("name") or identifier, "identifier": identifier}
            for key in ("description", "network", "cycle_view", "module_view"):
                if row.get(key) not in (None, ""):
                    data[key] = row[key]
            try:
                project = create_project(self.user, self.workspace, data)
            except Exception as error:  # Plane's serializer says why in its own shape
                detail = getattr(error, "detail", None)
                raise Skipped(f"Plane did not make the project: {detail or type(error).__name__}") from error
        have = {s.name.lower() for s in live(State.objects.filter(project=project))}
        has_default = live(State.objects.filter(project=project, default=True)).exists()
        last = State.objects.filter(project=project).count()
        for state in row.get("states") or []:
            name = str(state.get("name") or "").strip()
            if not name or name.lower() in have or state.get("group") not in widgets.GROUPS:
                continue
            last += 1
            State.objects.create(
                project=project,
                workspace=self.workspace,
                name=name,
                group=state["group"],
                color=state.get("color") or "#60646C",
                default=bool(state.get("default")) and not has_default,
                sequence=last * 15000,
            )
            has_default = has_default or bool(state.get("default"))
            have.add(name.lower())
        names = {label.name.lower() for label in live(Label.objects.filter(project=project))}
        for label in row.get("labels") or []:
            name = str(label.get("name") or "").strip()
            if name and name.lower() not in names:
                Label.objects.create(
                    project=project, workspace=self.workspace, name=name, color=label.get("color") or "#60646C"
                )
                names.add(name.lower())
        return made

    # -- states by themselves, as a project's States page adds one: after the project's last, never its default
    #    where it has one
    def a_state(self, row):
        project = self.project(row.get("project"))
        require_states(self.access, project)
        name = " ".join(str(row.get("name") or "").split())
        if not name:
            raise Skipped("it has no name")
        if len(name) > STATE_NAME_LIMIT:
            raise Skipped(f"its name is longer than {STATE_NAME_LIMIT} characters")
        if live(State.objects.filter(project=project, name__iexact=name)).exists():
            return False
        group = row.get("group")
        if group not in widgets.GROUPS:
            raise Skipped(f'its group, "{group}", is not one of {", ".join(widgets.GROUPS)}')
        last = State.objects.filter(project=project).aggregate(last=Max("sequence"))["last"] or 0
        has_default = live(State.objects.filter(project=project, default=True)).exists()
        state = State.objects.create(
            project=project,
            workspace=self.workspace,
            name=name,
            group=group,
            color=str(row.get("color") or STATE_COLOR)[:255],
            default=bool(row.get("default")) and not has_default,
            sequence=last + 15000,
        )
        self.access.record(
            "project",
            "state_added",
            "state",
            state.id,
            f'Added the state "{state.name}" to the {project.name} project, from a setup file',
            after=state_out(state),
        )
        return True

    # -- fields, with the keys they had: a hook's mapping and a dashboard's times name them
    def a_field(self, row):
        key, label, kind = row.get("key"), " ".join(str(row.get("label") or "").split()), row.get("type")
        fields = Field.objects.filter(workspace=self.workspace, retired_at__isnull=True)
        field = fields.filter(key=key).first()
        if field is not None and field.type != kind:
            raise Skipped(f'the workspace has a field with this key of another type, "{field.type}"')
        made = field is None
        if made:
            other = fields.filter(label__iexact=label).first()
            if other is not None:
                raise Skipped(f'the workspace has a field with this label under another key, "{other.key}"')
            field = Field(workspace=self.workspace, key=key, label=label, type=kind, help_text=row.get("help_text"))
            try:
                field.full_clean(exclude=["workspace"])
            except Exception as error:
                said = "; ".join(m for found in getattr(error, "message_dict", {}).values() for m in found)
                raise Skipped(said or "it is not a field TeamOS can keep") from error
            field.save()
        have = {o.label.lower() for o in field.options.filter(retired_at__isnull=True)}
        last = field.options.count()
        for option in (row.get("options") or []) if kind == "choice" else []:
            option = " ".join(str(option).split())
            if option and option.lower() not in have:
                FieldOption.objects.create(field=field, label=option, position=last)
                have.add(option.lower())
                last += 1
        return made

    # -- work item templates, as the Templates page adds one
    def a_template(self, row):
        project = self.project(row.get("project"))
        name = str(row.get("name") or "")
        if WorkItemTemplate.objects.filter(project=project, name__iexact=name, deleted_at__isnull=True).exists():
            return False
        said = f'The template "{name}" of {project.identifier}'
        fields = {f.key: f for f in Field.objects.filter(workspace=self.workspace, retired_at__isnull=True)}
        uses = []
        for use in row.get("fields") or []:
            field = fields.get(use.get("key"))
            if field is None:
                raise Skipped(f'its field "{use.get("key")}" is not one of the workspace\'s fields')
            uses.append({"field_id": str(field.id), "required": bool(use.get("required"))})
        state = None
        if row.get("state"):
            state = live(State.objects.filter(project=project, name__iexact=row["state"])).first()
            if state is None:
                self.notes.append(f'{said} has no starting state: the project has no state called "{row["state"]}".')
        labels = live(Label.objects.filter(project=project, name__in=row.get("labels") or []))
        emails = row.get("assignees") or []
        people = work_item_templates.assignable(project).filter(member__email__in=emails)
        if len(emails) > people.count():
            self.notes.append(f"{said} lost assignees: not everyone it named is a member of the project here.")
        roles = [
            str(role.id)
            for role in Role.objects.filter(workspace=self.workspace, name__in=row.get("assignee_roles") or [])
            if role.id in self.access.rolemap.roles
        ]
        if len(roles) < len(row.get("assignee_roles") or []):
            self.notes.append(f"{said} lost an assignee role: the org chart here has no role of that name.")
        is_default = bool(row.get("is_default"))
        if (
            is_default
            and WorkItemTemplate.objects.filter(project=project, is_default=True, deleted_at__isnull=True).exists()
        ):
            is_default = False
            self.notes.append(f"{said} is not the default: the project already has one.")
        work_item_templates.add(
            self.access,
            project,
            {
                "name": name,
                "about": row.get("about"),
                "is_default": is_default,
                "title": row.get("title"),
                "description_html": row.get("description_html"),
                "state_id": str(state.id) if state else None,
                "priority": row.get("priority"),
                "label_ids": [str(label.id) for label in labels],
                "assignee_ids": [] if roles else [str(m.member_id) for m in people],
                "assignee_required": bool(row.get("assignee_required")),
                "assignee_role_ids": roles,
                "fields": uses,
            },
        )
        return True

    # -- dashboards, the importer's own, as the Dashboards page adds one and its widgets
    def a_dashboard(self, row):
        name = str(row.get("name") or "")
        if Dashboard.objects.filter(workspace=self.workspace, owner=self.user, name__iexact=name.strip()).exists():
            return False
        project = self.project_named(row["project"]) if row.get("project") else None
        body = {"name": name, "description": row.get("description"), "sharing": row.get("sharing", "private")}
        if project is not None:
            body["project"] = str(project.id)
            if row.get("counts_everyone") is True and self.access.sees_everyone:
                body["counts_everyone"] = True
            elif row.get("counts_everyone"):
                self.notes.append(
                    f'The dashboard "{name}" counts each viewer their own work items: an admin changes it.'
                )
        made = dashboards.add_dashboard(self.access, body)["dashboard"]
        dashboard = Dashboard.objects.get(id=made["id"])
        if row.get("time_start"):
            try:
                time = {"start": row["time_start"], "end": row.get("time_end")}
                dashboard.time_start, dashboard.time_end = dashboards.time_of({"time": time}, project)
                dashboard.save(update_fields=["time_start", "time_end"])
            except TeamosError as error:
                self.notes.append(f'The dashboard "{name}" times its work items in progress: {why(error)}')
        position = 0
        for widget in row.get("widgets") or []:
            title = widget.get("title") if isinstance(widget, dict) else None
            try:
                kind = widgets.kind_of(widget.get("kind"))
                width = dashboards.size_of(widget, "width", WIDTHS, kind.width, "Width")
                height = dashboards.size_of(widget, "height", HEIGHTS, kind.height, "Height")
                Widget.objects.create(
                    workspace=self.workspace,
                    dashboard=dashboard,
                    kind=kind.key,
                    title=dashboards.widget_title(widget),
                    config=dashboards.widget_config(self.access, kind, widget),
                    position=position,
                    width=width,
                    height=height,
                )
                position += 1
            except (TeamosError, AttributeError) as error:
                said = why(error) if isinstance(error, TeamosError) else "it is not an object"
                self.notes.append(f'The widget "{title}" of the dashboard "{name}" was left out: {said}')
        return True

    # -- hooks, as the Hooks page adds one, without a secret anyone was shown
    def a_hook(self, row):
        project = self.project(row.get("project"))
        intake_hooks.require_admin(self.access, project)
        name = str(row.get("name") or "")
        if IntakeHook.objects.filter(project=project, name__iexact=name.strip()).exists():
            return False
        if IntakeHook.objects.filter(project=project).count() >= intake_hooks.MAX_HOOKS:
            raise Skipped(f"the {project.name} project has {intake_hooks.MAX_HOOKS} hooks")
        template = None
        if row.get("template"):
            template = WorkItemTemplate.objects.filter(
                project=project, name__iexact=row["template"], deleted_at__isnull=True
            ).first()
            if template is None:
                raise Skipped(f'the project has no template called "{row["template"]}"')
        said = f'The hook "{name}" of {project.identifier}'
        # A hook that signs or fetches cannot run until an admin gives its key or credentials back.
        waits = bool(row.get("had_signing_key") or row.get("had_credentials"))
        kept = a_uuid(row.get("id"))
        if kept is not None and IntakeHook.objects.filter(id=kept).exists():
            kept = None
        hook = IntakeHook(
            **({"id": kept} if kept else {}),
            workspace=self.workspace,
            project=project,
            name=intake_hooks.a_name(project, {"name": name}),
            about=row.get("about") or None,
            template=template,
            paused=bool(row.get("paused")) or waits,
            created_by=self.user,
            updated_by=self.user,
        )
        settings = {key: row[key] for key in HOOK_KEYS if key in row}
        intake_hooks.apply_settings(hook, {"adapter": HookAdapter.JSON, **settings})
        hook.mapping = intake_hooks.clean_mapping(project, template, row.get("mapping"), hook.mode)
        intake_hooks.new_secret(hook)  # never shown: an admin replaces it to get one
        hook.save()
        self.access.record(
            "project",
            "hook_added",
            "intake_hook",
            hook.id,
            f'Added the hook "{hook.name}" to the {project.name} project, from a setup file',
            after=intake_hooks.trail(hook),
        )
        needs = "its signing key or credentials, then un-pause it" if waits else "nothing else"
        address = "keeps its address" if kept else "has a new address"
        self.notes.append(f"{said} {address} and has a secret nobody was shown: replace the secret; it needs {needs}.")
        return True

    def run(self, kinds=KINDS):
        steps = {
            "departments": (lambda r: f'The department "{r.get("name")}"', self.a_department),
            "levels": (lambda r: f'The level "{r.get("name")}"', self.a_level),
            "roles": (lambda r: f'The role "{r.get("name")}"', self.a_role),
            "company_goals": (lambda r: f'The company goal "{r.get("name")}"', self.a_company_goal),
            "department_goals": (lambda r: f'The department goal "{r.get("name")}"', self.a_department_goal),
            "goals": (lambda r: f'The goal "{r.get("name")}" of {r.get("role")}', self.a_goal),
            "projects": (lambda r: f'The project "{r.get("identifier")}"', self.a_project),
            "states": (lambda r: f'The state "{r.get("name")}"', self.a_state),
            "fields": (lambda r: f'The field "{r.get("key")}"', self.a_field),
            "templates": (lambda r: f'The template "{r.get("name")}"', self.a_template),
            "dashboards": (lambda r: f'The dashboard "{r.get("name")}"', self.a_dashboard),
            "hooks": (lambda r: f'The hook "{r.get("name")}"', self.a_hook),
        }
        # A part the person may not change is left out whole, with the one reason.
        refused = set()
        for part, what, check in (
            (ORG, "The org structure", self.access.require_chart_editor),
            (GOALS, "The goals", lambda: kpis.seat_of(self.access).require_library()),
        ):
            if any(self.document.get(kind) for kind in part if kind in kinds):
                try:
                    check()
                except TeamosError as error:
                    refused.update(part)
                    self.notes.append(f"{what} was left out: {why(error)}")
        for kind in kinds:
            if kind in refused:
                continue
            if kind == "company_goals":
                self.rolemap()
                kpis.one_at_a_time("goals", self.workspace.id)
            self.each(kind, *steps[kind])
        if "goals" in kinds and "goals" not in refused:
            self.the_forms()
        return {
            "made": {kind: self.made[kind] for kind in kinds},
            "already": {kind: self.already[kind] for kind in kinds},
            "notes": self.notes,
        }


# What a page imports of a file, in this order: a template needs its fields, a hook its template.
PARTS = {
    "org": ORG,
    "goals": GOALS,
    "states": ("states",),
    "templates": ("fields", "templates"),
    "hooks": ("fields", "templates", "hooks"),
    "dashboards": ("dashboards",),
}


def checked(document):
    if not isinstance(document, dict) or document.get("teamos_setup") != VERSION:
        raise TeamosError(
            f'This is not a TeamOS setup file of version {VERSION}: it has no "teamos_setup": {VERSION}.',
            code="not_a_setup_file",
        )
    return document


def applied_part(access, document, part, project=None):
    """What one page imports: the states, the templates or the hooks of the file into this project (whichever
    project they were of), or its dashboards. Whoever may add them on that page may import them."""
    checked(document)
    if part == "states":
        require_states(access, project)
    elif part == "templates":
        work_item_templates.require_edit(access, project)
    elif part == "hooks":
        intake_hooks.require_admin(access, project)
    elif part == "org":
        access.require_chart_editor()
    elif part == "goals":
        kpis.seat_of(access).require_library()
    else:
        dashboards.require_adder(access)
    holds = PARTS[part] if part in ("org", "goals") else (part,)
    if not any(document.get(kind) for kind in holds):
        what = {"org": "org structure", "goals": "goals"}.get(part, part)
        raise TeamosError(f"This file holds no {what}: export one from a page like this one.", code="nothing_to_import")
    with transaction.atomic():
        return Import(access, document, into=project).run(PARTS[part])


def applied(access, document):
    """Add what the document holds and the workspace lacks, as the person of access: {made, already, notes}."""
    checked(document)
    if not access.is_admin:
        raise TeamosError("Only an admin of the workspace imports a setup file.", code="not_allowed", status=403)
    with transaction.atomic():
        return Import(access, document).run()


def importer_of(workspace, email=None):
    """Who an import from the command line runs as: the member with this email, or the workspace's owner."""
    if email:
        return User.objects.filter(email__iexact=email).first()
    return workspace.owner


# ---- the pages' Export and Import -------------------------------------------------------------------
class TemplatesFile(WorkspaceEndpoint):
    """GET, POST …/projects/<project_id>/templates/file/: the project's templates as a setup file, and such a
    file's templates added to the project."""

    def get(self, request, slug, project_id):
        return Response(templates_file(self.access, work_items.project_of(self.access, project_id)))

    def post(self, request, slug, project_id):
        project = work_items.project_of(self.access, project_id)
        return Response(applied_part(self.access, request.data, "templates", project), status=status.HTTP_200_OK)


class StatesFile(WorkspaceEndpoint):
    """GET, POST …/projects/<project_id>/states/file/: the project's states as a setup file, and such a file's
    states added to the project: those it lacks, by name, after its own."""

    def get(self, request, slug, project_id):
        return Response(states_file(self.access, work_items.project_of(self.access, project_id)))

    def post(self, request, slug, project_id):
        project = work_items.project_of(self.access, project_id)
        return Response(applied_part(self.access, request.data, "states", project), status=status.HTTP_200_OK)


class HooksFile(WorkspaceEndpoint):
    """GET, POST …/projects/<project_id>/hooks/file/: the project's hooks as a setup file (no secret, key or
    credentials), and such a file's hooks added to the project."""

    def get(self, request, slug, project_id):
        return Response(hooks_file(self.access, work_items.project_of(self.access, project_id)))

    def post(self, request, slug, project_id):
        project = work_items.project_of(self.access, project_id)
        return Response(applied_part(self.access, request.data, "hooks", project), status=status.HTTP_200_OK)


class OrgFile(WorkspaceEndpoint):
    """GET, POST …/structure/file/: the org structure (departments, levels, roles; no person) as a setup file, and
    such a file's added to the org chart. The instance admin's."""

    def get(self, request, slug):
        return Response(org_file(self.access))

    def post(self, request, slug):
        return Response(applied_part(self.access, request.data, "org"), status=status.HTTP_200_OK)


class GoalsFile(WorkspaceEndpoint):
    """GET, POST …/kpis/file/: the company's goals, department goals and every quarter's goals of a role (no mark)
    as a setup file, and such a file's added. Whoever changes the goals."""

    def get(self, request, slug):
        return Response(goals_file(self.access))

    def post(self, request, slug):
        return Response(applied_part(self.access, request.data, "goals"), status=status.HTTP_200_OK)


class DashboardFile(WorkspaceEndpoint):
    """GET …/dashboards/<dashboard_id>/file/: the dashboard as a setup file, for whoever sees it."""

    def get(self, request, slug, dashboard_id):
        return Response(dashboard_file(self.access, dashboard_id))


class DashboardsFile(WorkspaceEndpoint):
    """POST …/dashboards/file/: such a file's dashboards, added as the caller's own."""

    def post(self, request, slug):
        return Response(applied_part(self.access, request.data, "dashboards"), status=status.HTTP_200_OK)
