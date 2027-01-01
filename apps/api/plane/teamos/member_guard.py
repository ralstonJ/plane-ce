# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Projects, their settings, cycles and work items are the workspace admins' to change; a member reads them and
changes a work item's status (ADR 0021), while workspace_settings.MEMBERS_ONLY_READ is on. It is off (ADR 0026):
members create and change work as Plane and the org chart allow, and nothing here refuses them.

Anyone below an admin of the workspace (a member or a guest) is refused, in Plane's own views (the web app's and
the public API's), anything that adds, changes, archives or deletes:

- a project, or its settings: states, labels, estimates, members, invitations, publishing;
- a cycle, or which work items are in it; a module or a view of a project;
- a work item: creating one (in a project, as a draft or in Intake), any field but its status, its sub-work items,
  relations, links, modules, dates, archiving and deleting.

What stays theirs: changing a work item's status (a PATCH that sends `state_id`, or `state` in the public API, and
nothing else), commenting and reacting, attaching files, subscribing, and their own view settings and favourites.
Plane's own checks still apply after ours, so a guest of a project changes the status only where Plane lets them.

settings_guard.SettingsGuard, the middleware of ours in Plane's MIDDLEWARE, asks `answer()` for each request, by the
name of the URL Plane resolved, so Plane's views carry no marked line each. Pages are left as Plane has them: a page
is a document its members write together.
"""

import json

from django.db.models import Q
from django.http import JsonResponse
from django.utils import timezone

from . import workspace_settings
from .plane import ROLE, APIToken, WorkspaceMember

READ_ONLY = "MEMBER_READ_ONLY"
SAFE = {"GET", "HEAD", "OPTIONS"}

PROJECTS = (
    "You may not change projects or their settings: only an admin of the workspace does. You read them, and change "
    "the status of a work item."
)
MODULES_AND_VIEWS = "You may not add or change modules or views: only an admin of the workspace does. You read them."
CYCLES = "You may not add or change cycles: only an admin of the workspace does. You read them."
NEW_WORK_ITEM = "Work item not created: only an admin of the workspace creates work items."
WORK_ITEMS = (
    "You may not change this work item but for its status: only an admin of the workspace changes the rest. You may "
    "also comment on it and attach files."
)

# Plane's URL names (the web app's and the public API's), and which refusal each gets.
PROJECT_NAMES = {
    "project",  # create, change, delete (both APIs)
    "project-archive-unarchive",
    "project-states",
    "project-state",
    "states",
    "project-issue-labels",
    "project-bulk-labels",
    "label",
    "project-member",  # but leaving the project (members/leave/)
    "project-members",
    "project-member-invite",
    "project-deploy-board",
    "bulk-create-estimate-points",
    "estimate-points",
    "intake",
    "inbox",
}
# Modules and views of a project are its own too: a member reads them.
MODULE_AND_VIEW_NAMES = {
    "project-modules",
    "project-issue-module-links",
    "module-archive-unarchive",
    "modules",
    "modules-detail",
    "module-archive",
    "module-unarchive",
    "project-view",  # but the order of one's own projects in the sidebar (project-views/)
}
CYCLE_NAMES = {
    "project-cycle",
    "project-issue-cycle",
    "project-cycle-date",
    "transfer-issues",
    "cycle-archive-unarchive",
    "cycles",
    "cycle-issues",
}
WORK_ITEM_NAMES = {
    "project-issues-bulk",
    "bulk-archive-issues",
    "sub-issues",
    "project-issue-links",
    "project-issue-archive",
    "project-issue-archive-unarchive",
    "issue-relation",
    "project-issue-dates",
    "issue-module",
    "project-module-issues",
    "workspace-draft-issues",
    "workspace-drafts-issues",
    "intake-issue",
    "inbox-issue",
    "link",
    "work-item-link-list",
    "work-item-link-detail",
    "work-item-relation-list",
    "module-issues",
    "module-issues-detail",
}
# Where a POST makes a work item: a draft, a draft moved to a project, or one sent to Intake.
NEW_WORK_ITEM_NAMES = {"workspace-draft-issues", "workspace-drafts-issues", "intake-issue", "inbox-issue"}
# A work item itself: a status change is allowed, nothing else. The web app sends state_id (with the work item's
# id and project_id, which Plane does not change), the public API state.
STATUS_FIELDS = {
    "project-issue": ({"state_id"}, {"id", "project_id"}),
    "issue": ({"state"}, set()),
    "work-item-list": ({"state"}, set()),
    "work-item-detail": ({"state"}, set()),
}


def caller_id(request):
    """Who asks: the session's user (the web app), else the person of a valid API key (the public API, whose
    authentication runs only in the view, after the middleware)."""
    user = getattr(request, "user", None)
    if getattr(user, "is_authenticated", False):
        return user.id
    token = request.headers.get("X-Api-Key")
    if not token:
        return None
    return (
        APIToken.objects.filter(
            Q(expired_at__gt=timezone.now()) | Q(expired_at__isnull=True),
            token=token,
            is_active=True,
            user__is_active=True,
        )
        .values_list("user_id", flat=True)
        .first()
    )


def reads_only(user_id, slug):
    """True when the user is an active member of the workspace below its admins (a member or a guest), and
    members only read (workspace_settings.MEMBERS_ONLY_READ)."""
    if not slug or user_id is None:
        return False
    role = (
        WorkspaceMember.objects.filter(member_id=user_id, workspace__slug=slug, is_active=True)
        .values_list("role", flat=True)
        .first()
    )
    return role is not None and role < ROLE.ADMIN.value


def status_only(request, view_kwargs, fields, extra):
    """True when the request changes one work item's status and nothing else. Only a JSON body is read: Plane's
    views also parse form and multipart bodies, which this check would not see, so any other body is refused."""
    if request.method != "PATCH" or "pk" not in view_kwargs:
        return False
    if request.content_type != "application/json":
        return False
    try:
        body = json.loads(request.body or b"{}")
    except (ValueError, UnicodeDecodeError):
        return False
    if not isinstance(body, dict) or not body or not fields <= set(body):
        return False
    return set(body) <= fields | extra


def reason_for(request, url_name, view_kwargs):
    """The refusal for this request by its URL name, or None when it is not one we guard."""
    if url_name in PROJECT_NAMES:
        if url_name == "project-member" and request.path.rstrip("/").endswith("/members/leave"):
            return None
        return PROJECTS
    if url_name in MODULE_AND_VIEW_NAMES:
        if url_name == "project-view" and request.path.rstrip("/").endswith("/project-views"):
            return None
        return MODULES_AND_VIEWS
    if url_name in CYCLE_NAMES:
        return CYCLES
    if url_name in WORK_ITEM_NAMES:
        return NEW_WORK_ITEM if url_name in NEW_WORK_ITEM_NAMES and request.method == "POST" else WORK_ITEMS
    if url_name in STATUS_FIELDS:
        if request.method == "POST":
            return NEW_WORK_ITEM
        fields, extra = STATUS_FIELDS[url_name]
        return None if status_only(request, view_kwargs, fields, extra) else WORK_ITEMS
    return None


def answer(request, url_name, view_kwargs):
    """403 with the reason when a member (or guest) of the workspace asks to change what only its admins change;
    else None."""
    if request.method in SAFE:
        return None
    reason = reason_for(request, url_name, view_kwargs)
    if (
        not workspace_settings.MEMBERS_ONLY_READ
        or reason is None
        or not reads_only(caller_id(request), view_kwargs.get("slug"))
    ):
        return None
    return JsonResponse({"error": reason, "error_code": READ_ONLY}, status=403)
