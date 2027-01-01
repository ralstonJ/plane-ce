# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""The super admin: the TeamOS service provider's instance admin, made from plane.env, and the only one who
invites another instance admin (ADR 0023).

- Made at start. `manage.py teamos_super_admin` (run by the api's entrypoint, after configure_instance) reads
  TEAMOS_ADMIN_EMAIL and TEAMOS_ADMIN_PASSWORD, and TEAMOS_ADMIN_FIRST_NAME / TEAMOS_ADMIN_LAST_NAME when set (the
  first name is otherwise the address before its @). With no account at that address, it makes one with that
  password and makes it the instance admin; an account already there is made the instance admin, and its password
  is left as it is. Either way God mode counts as set up, so its setup form is never needed. The password is only
  the first one: a later change of plane.env does not change it. With the address or the password missing, a
  setting that is not an address, or a password Plane finds too weak, it says why in the log and makes nothing.
- Who it is. The super admin is the instance admin whose address is TEAMOS_ADMIN_EMAIL. Plane's Members settings
  show them as "Super admin", any other instance admin as "Instance admin".
- Inviting an instance admin. In Plane's invite form and in TeamOS's Add member form, the super admin can tick
  "Super user" on an address invited as Admin. That invitation (InstanceAdminInvitation) makes whoever accepts it
  an Admin of the workspace and an instance admin (grant), from the invitation link or from Plane's list of the
  person's invitations, only while its role is Admin (a role changed below Admin drops it: drop_below_admin).
  Nobody else may send one (refuse_invite), nor make an instance admin through Plane's own API (refuse_add).
- Never removed. Plane's API that removes an instance admin refuses the super admin (refuse_removal); TeamOS
  already keeps every instance admin's place in the workspace (members.py).
"""

import logging
import os
import uuid

from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import transaction
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response

from . import audit
from .errors import TeamosError
from .instance_setup import VARIABLE as EMAIL_VARIABLE
from .instance_setup import admin_email
from .models import InstanceAdminInvitation
from .plane import (
    ROLE,
    Instance,
    InstanceAdmin,
    Profile,
    User,
    WorkspaceMemberInvite,
    is_password_strong,
)

PASSWORD_VARIABLE = "TEAMOS_ADMIN_PASSWORD"
FIRST_NAME_VARIABLE = "TEAMOS_ADMIN_FIRST_NAME"
LAST_NAME_VARIABLE = "TEAMOS_ADMIN_LAST_NAME"
# The key a row of Plane's invite form carries when it invites an instance admin.
FIELD = "instance_admin"
GRANTED = "instance_admin_granted"
SUPER_ADMIN_ONLY = "SUPER_ADMIN_ONLY"

INVITE_REFUSED = (
    "Only the super admin can invite someone as a super user (an instance admin). Untick Super user, or ask the "
    "super admin to invite them."
)
ADMIN_ONLY = "A super user joins the workspace as an Admin: choose Admin for {emails}, or untick Super user."
ADD_REFUSED = "Only the super admin can make someone an instance admin: they invite them as a super user."
REMOVAL_REFUSED = "The super admin cannot be removed as an instance admin."

# What ensure() did, for the log and the tests.
CREATED = "created"
MADE_ADMIN = "made_admin"
ALREADY = "already"
NOT_SET = "not_set"
BAD_EMAIL = "bad_email"
WEAK_PASSWORD = "weak_password"
NO_INSTANCE = "no_instance"

log = logging.getLogger("plane.teamos")


# ---- who the super admin is ----------------------------------------------------------------------
def is_super_admin(user_id):
    """Whether the user is the super admin: the instance admin whose address is TEAMOS_ADMIN_EMAIL."""
    wanted = admin_email()
    if not wanted or not user_id:
        return False
    return InstanceAdmin.objects.filter(user_id=user_id, user__email__iexact=wanted).exists()


def super_admin_ids():
    """The user ids of the super admin (none, or one), as strings."""
    wanted = admin_email()
    if not wanted:
        return []
    rows = InstanceAdmin.objects.filter(user__email__iexact=wanted).values_list("user_id", flat=True)
    return [str(pk) for pk in rows]


# ---- made from plane.env -------------------------------------------------------------------------
def _env(name):
    return os.environ.get(name, "").strip()


def ensure():
    """Make the super admin from plane.env, once. Returns what it did (CREATED, MADE_ADMIN, ALREADY), or why it made
    nothing (NOT_SET, BAD_EMAIL, WEAK_PASSWORD, NO_INSTANCE), which it also writes to the log. The password is never
    written to the log."""
    email = admin_email()
    password = os.environ.get(PASSWORD_VARIABLE, "")
    if not email or not password:
        log.warning(
            "%s or %s is not set in plane.env: no super admin was made. Set both, then restart the api.",
            EMAIL_VARIABLE,
            PASSWORD_VARIABLE,
        )
        return NOT_SET
    try:
        validate_email(email)
    except ValidationError:
        log.warning("%s is not an email address: no super admin was made.", EMAIL_VARIABLE)
        return BAD_EMAIL
    with transaction.atomic():
        instance = Instance.objects.select_for_update().first()
        if instance is None:
            log.warning("The instance is not registered yet: no super admin was made.")
            return NO_INSTANCE
        user = User.objects.filter(email__iexact=email).first()
        if user is not None and InstanceAdmin.objects.filter(user=user).exists():
            result = ALREADY
        elif user is not None:
            make_admin(user, instance)
            result = MADE_ADMIN
        else:
            if not is_password_strong(password):
                log.warning(
                    "%s is too weak by Plane's rule: no super admin was made. Choose a longer password, with upper "
                    "and lower case letters, numbers and symbols.",
                    PASSWORD_VARIABLE,
                )
                return WEAK_PASSWORD
            first_name = _env(FIRST_NAME_VARIABLE)[:255] or email.split("@")[0][:255]
            user = User(
                email=email,
                username=uuid.uuid4().hex,
                first_name=first_name,
                last_name=_env(LAST_NAME_VARIABLE)[:255],
                is_password_autoset=False,
                is_active=True,
                token_updated_at=timezone.now(),
            )
            user.set_password(password)
            user.save()
            Profile.objects.get_or_create(user=user)
            InstanceAdmin.objects.create(user=user, instance=instance)
            result = CREATED
        if not instance.is_setup_done:
            instance.is_setup_done = True
            instance.save(update_fields=["is_setup_done", "updated_at"])
    if result == CREATED:
        log.info("The super admin %s was made from plane.env, as an instance admin.", email)
    elif result == MADE_ADMIN:
        log.info("The account %s was made the super admin (an instance admin); its password is unchanged.", email)
    return result


# ---- inviting an instance admin ------------------------------------------------------------------
def _ticked(row):
    return isinstance(row, dict) and row.get(FIELD) in (True, "true", "True", 1, "1")


def refuse_invite(user, emails):
    """None, or the refusal of Plane's invite form ([{"email", "role", "instance_admin"}, ...]) when a row invites an
    instance admin and the sender is not the super admin (403), or the row is not invited as Admin (400)."""
    ticked = [row for row in emails or [] if _ticked(row)]
    if not ticked:
        return None
    if not is_super_admin(user.id):
        return Response({"error": INVITE_REFUSED, "error_code": SUPER_ADMIN_ONLY}, status=status.HTTP_403_FORBIDDEN)
    not_admin = []
    for row in ticked:
        try:
            role = int(row.get("role", ROLE.MEMBER.value))
        except (TypeError, ValueError):
            role = None
        if role != ROLE.ADMIN.value:
            not_admin.append(str(row.get("email") or "").strip().lower())
    if not_admin:
        return Response(
            {"error": ADMIN_ONLY.format(emails=", ".join(not_admin)), "error_code": "SUPER_USER_ADMIN_ONLY"},
            status=status.HTTP_400_BAD_REQUEST,
        )
    return None


def check_ticked(user, row, role_key="invite_role"):
    """For TeamOS's own invitations (Members › Add member: people/invite/): whether the row invites a super user (an
    instance admin). Refuses as refuse_invite does: the sender is not the super admin (403), or the row is not
    invited as Admin (400)."""
    if not _ticked(row):
        return False
    if not is_super_admin(user.id):
        raise TeamosError(INVITE_REFUSED, code="not_allowed", status=403, fields={FIELD: INVITE_REFUSED})
    try:
        role = int(row.get(role_key))
    except (TypeError, ValueError):
        role = None
    if role != ROLE.ADMIN.value:
        message = ADMIN_ONLY.format(emails=str(row.get("email") or "").strip().lower() or "them")
        raise TeamosError(message, code="invalid", status=400, fields={FIELD: message})
    return True


def keep_invites(workspace, emails):
    """After Plane's invite view wrote its invitations: mark those of the rows that invite an instance admin."""
    for row in emails or []:
        if not _ticked(row) or not isinstance(row.get("email"), str):
            continue
        invitation = (
            WorkspaceMemberInvite.objects.filter(workspace=workspace, email__iexact=row["email"].strip())
            .order_by("-created_at")
            .first()
        )
        if invitation is not None:
            mark(invitation)


def mark(invitation):
    InstanceAdminInvitation.objects.get_or_create(
        invitation=invitation, defaults={"workspace_id": invitation.workspace_id}
    )


def is_marked(invitation):
    return InstanceAdminInvitation.objects.filter(invitation_id=invitation.pk).exists()


def carry(old, new):
    """Resend invite: the new invitation invites an instance admin when the old one did."""
    if is_marked(old):
        mark(new)


def drop_below_admin(sender, instance, **kwargs):
    """post_save of a WorkspaceMemberInvite (apps.py): an invitation whose role is changed below Admin (Plane's
    invitation API, the web's or the public one) no longer invites an instance admin."""
    if instance.pk and instance.role != ROLE.ADMIN.value:
        InstanceAdminInvitation.objects.filter(invitation_id=instance.pk).delete()


def make_admin(user, instance):
    """Make the user an instance admin, reviving the row Plane soft-deleted when they were removed before (the
    table holds one row per user and instance, deleted or not)."""
    row = InstanceAdmin.all_objects.filter(user=user, instance=instance).first()
    if row is None:
        InstanceAdmin.objects.create(user=user, instance=instance)
    elif row.deleted_at is not None:
        row.deleted_at = None
        row.save(update_fields=["deleted_at", "updated_at"])


def grant(invitation, user):
    """Make the user an instance admin when the invitation they accepted invites one, as an Admin of the workspace.
    Inside the caller's transaction, before the invitation is deleted."""
    if invitation.role != ROLE.ADMIN.value or not is_marked(invitation):
        return False
    if InstanceAdmin.objects.filter(user=user).exists():
        return False
    instance = Instance.objects.first()
    if instance is None:
        return False
    make_admin(user, instance)
    audit.record(
        invitation.workspace,
        user,
        "workspace",
        GRANTED,
        "invitation",
        invitation.id,
        f"{user.email} became a super user (an instance admin), from the invitation",
        after={"email": user.email, "instance_admin": True},
    )
    return True


def grant_all(user, invitations):
    """For Plane's list of the person's own invitations: grant() for each one accepted."""
    for invitation in invitations:
        grant(invitation, user)


# ---- Plane's own API of instance admins ----------------------------------------------------------
def refuse_add(user):
    """None for the super admin; else the refusal of Plane's API that makes someone an instance admin."""
    if is_super_admin(user.id):
        return None
    return Response({"error": ADD_REFUSED, "error_code": SUPER_ADMIN_ONLY}, status=status.HTTP_403_FORBIDDEN)


def refuse_removal(pk):
    """None, or the refusal of Plane's API that removes an instance admin (by the InstanceAdmin's id) when it is the
    super admin's."""
    row = InstanceAdmin.objects.filter(pk=pk).values_list("user_id", flat=True).first()
    if row is None or not is_super_admin(row):
        return None
    return Response({"error": REMOVAL_REFUSED, "error_code": SUPER_ADMIN_ONLY}, status=status.HTTP_403_FORBIDDEN)
