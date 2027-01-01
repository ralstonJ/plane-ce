# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Dashboard templates: dashboards ready made, which a member starts a dashboard of their own from (New
dashboard, "Start from") and then changes as they like. A template is code, not a row: the dashboard made from it
is an ordinary dashboard with its own widgets, so changing it changes no template and no one else's dashboard.

The "Work overview" template has tiles, charts and a table as widgets that count the work items of the projects
of whoever looks. A Survey KPI is not a template: it is a dashboard a company makes of ordinary widgets with
measures (widgets.py), on the project it is about, and shares with its people, who copy it if they want their
own. A template is for figures every company wants; register() and available are there for one a module offers
only where it is on.
"""

from dataclasses import dataclass, field
from typing import Callable

from . import widgets
from .errors import TeamosError


@dataclass(frozen=True)
class Template:
    key: str
    name: str
    description: str
    widgets: tuple  # (kind, title, config, width, height), in their order on the dashboard
    available: Callable = field(default=lambda access: True)


TEMPLATES = {}


def register(template):
    TEMPLATES[template.key] = template
    return template


register(
    Template(
        key="overview",
        name="Work overview",
        description=(
            "The old Dashboard's figures: work items pending, in progress, completed and overdue; by state and by "
            "priority; completed by project, and created against completed, over the last 90 days; the workload of "
            "each assignee; a table by project; and the overdue work items themselves."
        ),
        widgets=(
            ("count", "Pending work items", {"state_groups": ["backlog", "unstarted"]}, 3, 1),
            ("count", "In progress work items", {"state_groups": ["started"]}, 3, 1),
            ("count", "Completed work items", {"state_groups": ["completed"]}, 3, 1),
            ("count", "Overdue work items", {"overdue": True}, 3, 1),
            ("bar", "Work items by state", {"by": "state_group"}, 6, 2),
            ("bar", "Work items by priority", {"by": "priority"}, 6, 2),
            ("line", "Completed, by project", {"series": "completed_by_project", "period": "90d"}, 6, 2),
            ("line", "Created and completed", {"series": "flow", "period": "90d"}, 6, 2),
            ("bar", "Workload by assignee", {"by": "assignee", "stack": True}, 12, 2),
            ("table", "By project", {"rows": "project"}, 12, 2),
            ("list", "Overdue, the longest overdue first", {"overdue": True, "sort": "due"}, 12, 2),
        ),
    )
)


register(
    Template(
        key="goals",
        name="Company goals",
        description=(
            "How the company is doing against its goals this quarter: each company goal with the people who "
            "exceeded, met or did not meet their goals under it."
        ),
        widgets=(("goal_progress", "Company goals", {}, 12, 4),),
    )
)


register(
    Template(
        key="sprints",
        name="Sprints",
        description=(
            "For projects that use cycles: the work items closed in each sprint and added to it as lines, those "
            "carried over to a later sprint by assignee, and a row for each sprint; over the last 7, 30 or 90 "
            "days, or two quarters side by side."
        ),
        widgets=(
            ("sprint_flow", "Closed and added, sprint by sprint", {}, 12, 2),
            ("sprint_carry", "Carried over, by sprint", {}, 12, 3),
            ("sprints", "Sprints compared", {}, 12, 3),
        ),
    )
)


def listed(access):
    """The templates this member may start from, for New dashboard."""
    return [
        {"id": t.key, "name": t.name, "description": t.description, "widget_count": len(t.widgets)}
        for t in TEMPLATES.values()
        if t.available(access)
    ]


def widgets_of(access, key):
    """The template's widgets, their settings checked as a widget added by hand would be:
    [(kind, title, config, width, height)]."""
    template = TEMPLATES.get(key) if isinstance(key, str) else None
    if template is None or not template.available(access):
        names = ", ".join(t["id"] for t in listed(access))
        message = f'There is no template "{key}". The templates are: {names}.'
        raise TeamosError(message, code="invalid", status=400, fields={"template": message})
    return [
        (kind, title, widgets.kind_of(kind).clean(access.workspace, config), width, height)
        for kind, title, config, width, height in template.widgets
    ]
