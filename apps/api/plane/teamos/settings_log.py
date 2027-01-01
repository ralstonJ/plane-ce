# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""What is changed on Plane's workspace settings pages, written to the audit trail (area Workspace): who, when,
and the values before and after.

settings_guard.SettingsGuard, already in front of these pages, calls before() once a request is let through,
which reads what the change is about, and after() once Plane's view has answered, which writes the row when it
succeeded (2xx). So Plane's views carry no marked line each, and a refused or failed change writes nothing.

- General: the workspace's name, company size, time zone and logo; deleting the workspace.
- Members: deactivating a member (Plane's Remove), and leaving the workspace. A role change is written by
  members.record_role_change, and reactivating by members.reactivate.
- Invitations sent with Plane's Invite form, and an invitation's role changed. Cancelling is written by
  invitations.withdrawn, and resending by invitations.resend.
- Webhooks: added, changed, removed, and a new secret key (never the key itself).
- Exports: work items exported, and as what.

The company's industry and working week are written by workspace_settings.
"""

import json

from . import audit
from .invitations import ACCESS
from .plane import Webhook, Workspace, WorkspaceMember, WorkspaceMemberInvite, log_exception

WRITES = {"POST", "PUT", "PATCH", "DELETE"}
GENERAL = {"name": "Name", "organization_size": "Company size", "timezone": "Time zone"}
EVENTS = {
    "project": "Projects",
    "issue": "Work items",
    "module": "Modules",
    "cycle": "Cycles",
    "issue_comment": "Work item comments",
}
ATTRIBUTE = "_teamos_settings_log"


def general(workspace):
    row = {key: getattr(workspace, key) for key in GENERAL}
    row["logo"] = str(workspace.logo_asset_id) if workspace.logo_asset_id else None
    return row


def webhook(row):
    if row is None:
        return None
    return {
        "id": str(row.id),
        "url": row.url,
        "is_active": row.is_active,
        "events": [label for key, label in EVENTS.items() if getattr(row, key)],
    }


def access_of(role):
    return ACCESS.get(role, str(role))


# ---- before Plane's view ------------------------------------------------------------------------
def before(request, url_name, kwargs):
    """What a change on a settings page is about, kept on the request for after(); None for anything else."""
    if request.method not in WRITES or not kwargs.get("slug") or not request.user.is_authenticated:
        return  # only the web app's session is seen here: a client of Plane's API is not written
    workspace = Workspace.objects.filter(slug=kwargs["slug"]).first()
    if workspace is None:
        return
    pk = kwargs.get("pk")
    seen = {"workspace": workspace, "url": url_name, "method": request.method, "path": request.path}
    if url_name in ("workspace", "workspace-file-assets"):
        seen["general"] = general(workspace)
    elif url_name == "workspace-member" and pk and request.method == "DELETE":
        seen["member"] = WorkspaceMember.objects.filter(workspace=workspace, pk=pk).select_related("member").first()
    elif url_name == "leave-workspace-members":
        seen["member"] = (
            WorkspaceMember.objects.filter(workspace=workspace, member=request.user, is_active=True)
            .select_related("member")
            .first()
        )
    elif url_name == "workspace-invitations" and request.method == "POST":
        seen["invitations"] = set(
            WorkspaceMemberInvite.objects.filter(workspace=workspace).values_list("id", flat=True)
        )
    elif url_name == "workspace-invitations" and pk and request.method == "PATCH":
        seen["invitation"] = WorkspaceMemberInvite.objects.filter(workspace=workspace, pk=pk).first()
    elif url_name == "webhooks":
        seen["webhook"] = webhook(Webhook.objects.filter(workspace=workspace, pk=pk).first()) if pk else None
        seen["webhooks"] = set(Webhook.objects.filter(workspace=workspace).values_list("id", flat=True))
    elif url_name == "export-issues":
        try:
            seen["export"] = json.loads(request.body or b"{}")
        except ValueError:
            seen["export"] = {}
    else:
        return
    setattr(request, ATTRIBUTE, seen)


# ---- after Plane's view -------------------------------------------------------------------------
def after(request, response):
    seen = getattr(request, ATTRIBUTE, None)
    if seen is None or not 200 <= response.status_code < 300:
        return
    try:
        for summary, action, entity_type, entity_id, was, now in rows(seen):
            audit.record(
                seen["workspace"], request.user, "workspace", action, entity_type, entity_id, summary, was, now
            )
    except Exception as exc:  # the change is made: a row that cannot be written must not undo the answer
        log_exception(exc)


def rows(seen):
    """(summary, action, entity type, entity id, before, after) for each row to write."""
    workspace, url, method = seen["workspace"], seen["url"], seen["method"]
    if url in ("workspace", "workspace-file-assets"):
        if url == "workspace" and method == "DELETE":
            yield (
                f'Deleted the workspace "{workspace.name}"',
                "workspace_deleted",
                "workspace",
                workspace.id,
                None,
                None,
            )
            return
        yield from general_rows(workspace, seen["general"])
    elif url in ("workspace-member", "leave-workspace-members"):
        member = seen["member"]
        if member is None:
            return
        state = {"email": member.member.email, "role": access_of(member.role)}
        if url == "workspace-member":
            summary, action = (
                f"Deactivated {member.member.email} ({state['role']}) in the workspace",
                "member_deactivated",
            )
        else:
            summary, action = f"{member.member.email} left the workspace", "member_left"
        yield summary, action, "member", member.id, {**state, "is_active": True}, {**state, "is_active": False}
    elif url == "workspace-invitations" and method == "POST":
        new = WorkspaceMemberInvite.objects.filter(workspace=workspace).exclude(id__in=seen["invitations"])
        for row in new.order_by("email"):
            yield (
                f"Invited {row.email} to the workspace as {access_of(row.role)}",
                "invitation_sent",
                "invitation",
                row.id,
                None,
                {"id": row.id, "email": row.email, "role": access_of(row.role)},
            )
    elif url == "workspace-invitations":
        old = seen["invitation"]
        row = WorkspaceMemberInvite.objects.filter(pk=old.pk).first() if old else None
        if row and row.role != old.role:
            yield (
                f"Changed the invitation to {row.email} from {access_of(old.role)} to {access_of(row.role)}",
                "invitation_role_changed",
                "invitation",
                row.id,
                {"role": access_of(old.role)},
                {"role": access_of(row.role)},
            )
    elif url == "webhooks":
        yield from webhook_rows(workspace, seen, method)
    elif url == "export-issues":
        body = seen["export"]
        projects = body.get("project") or []
        which = f"{len(projects)} project{'s' if len(projects) != 1 else ''}" if projects else "all their projects"
        kind = str(body.get("provider") or "a file").upper()
        yield (
            f"Exported the work items of {which} as {kind}",
            "work_items_exported",
            "workspace",
            workspace.id,
            None,
            {
                "provider": body.get("provider"),
                "projects": projects,
            },
        )


def general_rows(workspace, was):
    now = general(Workspace.objects.get(pk=workspace.pk))
    changed = [key for key in GENERAL if was[key] != now[key]]
    if changed:
        words = "; ".join(f'{GENERAL[key]} from "{was[key] or "none"}" to "{now[key] or "none"}"' for key in changed)
        yield (
            f"Changed the workspace's General settings: {words}",
            "general_changed",
            "workspace",
            workspace.id,
            {key: was[key] for key in changed},
            {key: now[key] for key in changed},
        )
    if was["logo"] != now["logo"]:
        summary = "Removed the workspace's logo" if now["logo"] is None else "Changed the workspace's logo"
        yield summary, "logo_changed", "workspace", workspace.id, {"logo": was["logo"]}, {"logo": now["logo"]}


def webhook_rows(workspace, seen, method):
    was = seen["webhook"]
    if method == "POST" and seen["path"].rstrip("/").endswith("regenerate"):
        if was:
            yield (
                f"Generated a new secret key for the webhook to {was['url']}",
                "webhook_secret_regenerated",
                "webhook",
                was["id"],
                None,
                None,
            )
    elif method == "POST":
        for row in Webhook.objects.filter(workspace=workspace).exclude(id__in=seen["webhooks"]):
            now = webhook(row)
            yield f"Added the webhook to {row.url}", "webhook_added", "webhook", row.id, None, now
    elif method == "DELETE":
        if was:
            yield f"Removed the webhook to {was['url']}", "webhook_removed", "webhook", was["id"], was, None
    elif was:
        now = webhook(Webhook.objects.filter(pk=was["id"]).first())
        if now and now != was:
            changed = [key for key in ("url", "is_active", "events") if was[key] != now[key]]
            yield (
                f"Changed the webhook to {now['url']}: " + ", ".join(changed).replace("is_active", "on or off"),
                "webhook_changed",
                "webhook",
                was["id"],
                {key: was[key] for key in changed},
                {key: now[key] for key in changed},
            )
