# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Plane's workspace settings, but Members, are the super user's (the instance admin's).

An admin of the workspace who is not the super user sees only Members under workspace settings (the web app's
sidebar and its pages), and Plane's views behind the others refuse them: General (changing or deleting the
workspace, PATCH and DELETE of `workspace`), Webhooks (every method of `webhooks`) and Exports (every method of
`export-issues`). Members and guests keep what Plane gives them. One middleware does it, by the name of the URL
Plane resolved, so Plane's views carry no marked line each; it is listed in Plane's MIDDLEWARE (settings/common.py)
after Django's authentication, whose session sets request.user. It also has each change written to the audit
trail (settings_log).

The company's industry and working week, on the General page, are the super user's too
(workspace_settings.COMPANY_SUPER_USER_ONLY).

member_guard.py is asked here first: while members only read (workspace_settings.MEMBERS_ONLY_READ, off since
ADR 0026), it refuses a member any change of a project, cycle or work item but for a work item's status.

Invitations are the admins'. Plane lets a member (not a guest) invite, and change or cancel an invitation; only an
admin of the workspace may (`workspace-invitations`): anyone else is refused, but for reading the list, which
Plane's Members page reads for every reader before the members, and which answers a non-admin with none.
"""

from django.http import JsonResponse

from . import invite_links, member_guard, names, settings_log
from .members import SUPER_USER_ONLY, is_instance_admin
from .plane import ROLE, WorkspaceMember

ADMIN_ONLY = "ADMIN_ONLY"
INVITATIONS = "Only an admin of the workspace invites people, or resends or cancels an invitation."

GENERAL = "Only the super user (the instance admin) changes the workspace's General settings or deletes the workspace."
WEBHOOKS = "Only the super user (the instance admin) manages the workspace's webhooks."
EXPORTS = "Only the super user (the instance admin) exports the workspace's work items."

# Plane's URL name -> (the methods refused, the reason).
GUARDED = {
    "workspace": ({"PATCH", "PUT", "DELETE"}, GENERAL),
    "webhooks": (None, WEBHOOKS),
    "export-issues": (None, EXPORTS),
}


def _role(user, slug):
    """The user's role in the workspace, or None when they are not an active member."""
    return (
        WorkspaceMember.objects.filter(member_id=user.id, workspace__slug=slug, is_active=True)
        .values_list("role", flat=True)
        .first()
    )


def invitations_answer(user, slug, method, has_pk):
    """For a reader who is a member of the workspace but not an admin: [] for reading the list, else the refusal.
    None for an admin, and for anyone who is not a member (Plane refuses them)."""
    if not slug or not getattr(user, "is_authenticated", False):
        return None
    role = _role(user, slug)
    if role is None or role >= ROLE.ADMIN.value:
        return None
    if method == "GET" and not has_pk:
        return JsonResponse([], safe=False)
    return JsonResponse({"error": INVITATIONS, "error_code": ADMIN_ONLY}, status=403)


def refusal(user, slug, url_name, method):
    """The reason, when this is one of the guarded settings and the user is an admin of the workspace who is not
    the super user; else None."""
    guarded = GUARDED.get(url_name)
    if guarded is None or not slug or not getattr(user, "is_authenticated", False):
        return None
    methods, reason = guarded
    if methods is not None and method not in methods:
        return None
    if _role(user, slug) != ROLE.ADMIN.value or is_instance_admin(user.id):
        return None
    return reason


class SettingsGuard:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        settings_log.after(request, response)  # what was changed, once Plane's view has made it
        return response

    def process_view(self, request, view_func, view_args, view_kwargs):
        match = getattr(request, "resolver_match", None)
        if match is None:
            return None
        # While members only read, they change nothing in projects, cycles and work items but a status.
        refused = member_guard.answer(request, match.url_name, view_kwargs)
        if refused is not None:
            return refused
        # One's first and last name are the org chart's: only the instance admin changes their own (ADR 0024).
        if match.url_name == "users" and (refused := names.refusal(request)) is not None:
            return refused
        # Plane's link of an invitation, by its id, is switched off: TeamOS mails a token-only link (ADR 0022).
        if match.url_name == "workspace-join":
            return JsonResponse({"error": invite_links.OLD_LINK, "error_code": "OLD_INVITATION_LINK"}, status=410)
        if match.url_name == "workspace-invitations":
            answer = invitations_answer(request.user, view_kwargs.get("slug"), request.method, "pk" in view_kwargs)
        else:
            reason = refusal(request.user, view_kwargs.get("slug"), match.url_name, request.method)
            answer = reason and JsonResponse({"error": reason, "error_code": SUPER_USER_ONLY}, status=403)
        if answer is None:
            settings_log.before(request, match.url_name, view_kwargs)
        return answer
