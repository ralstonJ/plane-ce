# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Plane's public API changes and removes a project's members by the rules of Plane's web app.

The web app's view (app/views/project/member.py) checks who may change whose project role and who may remove
whom. The public API's (api/views/member.py) asks only that the caller is an admin of the project, so a key
did what the web app refuses: a project admin demoted an equal admin, made someone an admin, or changed their
own role, and a membership could be handed to another person. The API's view calls these in marked lines, before
its own work. The messages are the web app's own, so both say the same thing.

The rules, as the web app has them. A workspace admin is not held by the first three:
- nobody changes their own project role;
- nobody changes the role of a member whose role is equal to theirs or higher;
- nobody gives a role equal to their own or higher;
- nobody removes themself (they leave), or a member with a higher role than theirs.
A membership is one person's: it is not given to another, since that removes the first without saying so.
"""

from rest_framework import status
from rest_framework.response import Response

from .plane import ROLE, ProjectMember, WorkspaceMember

OWN_ROLE = "You cannot update your own role"
EQUAL_OR_HIGHER = "You cannot update the role of a member with a role equal to or higher than your own"
ASSIGN_EQUAL_OR_HIGHER = "You cannot assign a role equal to or higher than your own"
ANOTHER_PERSON = "A membership cannot be given to another person. Remove this member, and add the other one."
REMOVE_SELF = "You cannot remove yourself from the project. Leave the project instead."
REMOVE_HIGHER = "You cannot remove a user having role higher than you"


def _refused(message, code=status.HTTP_403_FORBIDDEN):
    return Response({"error": message}, status=code)


def _caller(user, membership):
    """(the caller's own membership of the project, whether they are an admin of the workspace)."""
    own = ProjectMember.objects.filter(project_id=membership.project_id, member=user, is_active=True).first()
    is_workspace_admin = WorkspaceMember.objects.filter(
        workspace_id=membership.workspace_id, member=user, role=ROLE.ADMIN.value, is_active=True
    ).exists()
    return own, is_workspace_admin


def refuse_change(user, membership, data):
    """None, or the refusal of a PATCH of a project membership through the public API."""
    if not hasattr(data, "get"):
        return None  # not an object: Plane's serializer says so
    if data.get("member") not in (None, "") and str(data.get("member")) != str(membership.member_id):
        return _refused(ANOTHER_PERSON, status.HTTP_400_BAD_REQUEST)
    if "role" not in data:
        return None
    own, is_workspace_admin = _caller(user, membership)
    if is_workspace_admin or own is None:
        return None
    if own.id == membership.id:
        return _refused(OWN_ROLE, status.HTTP_400_BAD_REQUEST)
    if membership.role >= own.role:
        return _refused(EQUAL_OR_HIGHER)
    try:
        new_role = int(data.get("role"))
    except (TypeError, ValueError):
        return None  # not a role: Plane's serializer says so
    if new_role >= own.role:
        return _refused(ASSIGN_EQUAL_OR_HIGHER)
    return None


def refuse_removal(user, membership):
    """None, or the refusal of a DELETE of a project membership through the public API."""
    own, _ = _caller(user, membership)
    if own is None:
        return None
    if own.id == membership.id:
        return _refused(REMOVE_SELF, status.HTTP_400_BAD_REQUEST)
    if own.role < membership.role:
        return _refused(REMOVE_HIGHER, status.HTTP_400_BAD_REQUEST)
    return None
