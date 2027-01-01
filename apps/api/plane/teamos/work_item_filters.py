# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""The filter a person starts with on a project's work items (ADR 0043).

Plane keeps one filter for each person and project (its project user properties) and opens the project's Work
items with it. The first time someone who is neither the instance admin nor an admin of the workspace opens a
project's work items, their filter is set to the work items assigned to them. It is a start, not a rule: they
change or clear it as any filter, and it is not set again (teamos_starting_filter keeps that it was done). An
admin starts with no filter, as Plane has it.

Two people are left as Plane has them: whoever has a filter already, and a guest of a project that shows guests
only what they made, whose list is their own as it is.
"""

from django.db import transaction

from .models import StartingFilter
from .permissions import sees_everyone
from .plane import ROLE, ProjectMember


def assigned_to(user):
    """Plane's filter expression for "Assignees is <user>", as its Work items page writes one."""
    return {"and": [{"assignee_id__in": str(user.id)}]}


def sees_only_their_own(user, project):
    """A guest of a project that shows guests only the work items they made."""
    if project.guest_view_all_features:
        return False
    return ProjectMember.objects.filter(
        project=project, member=user, role=ROLE.GUEST.value, is_active=True, deleted_at__isnull=True
    ).exists()


def start(user, properties):
    """Called when Plane reads a person's filters for a project (ProjectUserDisplayPropertyEndpoint.get), with
    Plane's row of them: sets the filter once, as the module says, through Plane's own serializer."""
    from plane.app.serializers import ProjectUserPropertySerializer

    with transaction.atomic():
        _, first = StartingFilter.objects.get_or_create(
            project_id=properties.project_id, user=user, defaults={"workspace_id": properties.workspace_id}
        )
        if not first or properties.rich_filters or sees_everyone(user, properties.workspace_id):
            return
        if sees_only_their_own(user, properties.project):
            return
        serializer = ProjectUserPropertySerializer(properties, data={"rich_filters": assigned_to(user)}, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
