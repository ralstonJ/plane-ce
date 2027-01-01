# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""The link in an invitation email: a token and nothing else (ADR 0022).

Plane's link carries the invitation's id, the workspace and a JWT, which anyone holding it can decode to read
the address and the role, and its id alone opens Plane's public page about the invitation. TeamOS mails
/invite/<token> instead:

- The token is 32 random bytes (secrets.token_urlsafe). Only its SHA-256 hash is kept (InvitationLink, one row
  per invitation), so the link is in the email and nowhere else; mailing the invitation again replaces it, and
  the earlier link stops working. Plane's task makes it as it mails the invitation (new_path(), in a marked
  line of plane/bgtasks/workspace_invitation_task.py), and no longer keeps the email's text, which held it.
- The link is the proof that its holder reads the invited mailbox, as an emailed code would be. Someone new
  sets up their account on its page (set_up(): the invited address and the name the admin typed when inviting,
  fixed; a password when God mode's Passwords are on) and joins the workspace in the same step, with no code. Someone with an account signs in
  as they always do and joins with one click (join()), as the address the invitation is for.
- A new account can be made in no other way while sign-up is by invitation only: Plane's sign-up check refuses
  an address without one of these links (signup.refuse_new_account, a marked line in its adapter), and the email
  step sends an invited address to the link instead of mailing it a code (signup.reason).
- Plane's own link and its page about an invitation by id are switched off (settings_guard answers OLD_LINK
  for them), and Plane's Members page offers no Copy link, which built Plane's link.

What the page learns about an invitation, it learns only with the token: the address, the workspace, who
invited them and until when. A token that matches nothing says only that.
"""

import hashlib
import os
import secrets

from django.db import transaction
from django.utils import timezone

from . import audit, invitations, super_admin, two_factor
from .errors import TeamosError
from .models import InstanceAdminInvitation, InvitationLink
from .plane import (
    AUTHENTICATION_ERROR_CODES,
    AuthenticationException,
    CredentialAdapter,
    Profile,
    User,
    WorkspaceMember,
    WorkspaceMemberInvite,
    get_configuration_value,
    invalidate_cache_directly,
    post_user_auth_workflow,
    user_login,
)

PATH = "/invite/"
JOINED = "invitation_accepted"
# The attribute of the request that lets Plane's sign-up check make the account (signup.refuse_new_account).
REQUEST_ATTRIBUTE = "teamos_invitation"

NO_SUCH_LINK = (
    "This invitation link does not work: it may be mistyped, or a newer invitation email replaced it. Use the "
    "link in the latest invitation email you were sent, or ask an admin of the workspace to send it again."
)
OLD_LINK = (
    "This invitation link is no longer used. Open the latest invitation email you were sent, or ask an admin of "
    "the workspace to send the invitation again."
)
NAME_NEEDED = "Type your first name."
NAME_TOO_LONG = "Keep each name to 255 characters."
PASSWORD_NEEDED = "Choose a password for your account."
PASSWORD_WEAK = (
    "Choose a stronger password: at least 8 characters, with upper and lower case letters, a number and a symbol."
)


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def new_path(invitation):
    """A new link for the invitation, replacing any earlier one: the path to mail, with its token."""
    token = secrets.token_urlsafe(32)
    InvitationLink.objects.update_or_create(
        invitation=invitation, defaults={"workspace_id": invitation.workspace_id, "token_hash": digest(token)}
    )
    return f"{PATH}{token}"


# ---- finding the invitation of a link -----------------------------------------------------------
def gone(row):
    """Why the link of an invitation that is no longer there does not open, as (message, code)."""
    message, code = invitations.gone_reason(row)
    return TeamosError(message, code=code, status=410)


def find(token, *, lock=False):
    """The invitation the token opens. Refuses, with the reason, a token that matches no link (404), an
    invitation that was accepted, cancelled or sent again (410), and one that has expired (410)."""
    if not isinstance(token, str) or not token or len(token) > 200:
        raise TeamosError(NO_SUCH_LINK, code="invalid_link", status=404)
    link = InvitationLink.objects.filter(token_hash=digest(token)).first()
    if link is None:
        raise TeamosError(NO_SUCH_LINK, code="invalid_link", status=404)
    rows = WorkspaceMemberInvite.objects.select_related("workspace")
    if lock:
        rows = rows.select_for_update(of=("self",))
    invitation = rows.filter(pk=link.invitation_id, workspace__deleted_at__isnull=True).first()
    if invitation is None:
        row = WorkspaceMemberInvite.all_objects.select_related("workspace").filter(pk=link.invitation_id).first()
        if row is None:
            raise TeamosError(NO_SUCH_LINK, code="invalid_link", status=404)
        raise gone(row)
    if invitations.is_expired(invitation):
        when = invitations.expires_at(invitation)
        raise TeamosError(
            f"This invitation expired on {invitations.day(when, invitation.workspace)}. Invitations are valid for "
            f"{invitations.VALID_DAYS} days: {invitations.SEND_IT_AGAIN}.",
            code="INVITATION_EXPIRED",
            status=410,
            expired_at=when.isoformat(),
        )
    return invitation


def passwords_on():
    """God mode's "Passwords" is on: a new account chooses one. Off, it signs in by emailed code only."""
    (value,) = get_configuration_value(
        [{"key": "ENABLE_EMAIL_PASSWORD", "default": os.environ.get("ENABLE_EMAIL_PASSWORD", "1")}]
    )
    return value == "1"


def details(request, token):
    """What the page of a link shows: the invitation, and what its holder does next (`next`): "set_up" an
    account, "sign_in" to the one the address has, "join" as the signed-in person, or "switch" from another
    account to the invited one."""
    invitation = find(token)
    account = User.objects.filter(email__iexact=invitation.email).first()
    signed_in = request.user.email if request.user.is_authenticated else None
    if signed_in and signed_in.lower() == invitation.email.lower():
        next_step = "join"
    elif signed_in:
        next_step = "switch"
    elif account:
        next_step = "sign_in"
    else:
        next_step = "set_up"
    inviter = invitation.created_by
    named = invitations.name_of(invitation)
    return {
        "email": invitation.email,
        # The name the admin typed when inviting: the account takes it, and the page asks for none. Null for an
        # invitation sent without (before names were asked, or by Plane's API): the page asks for it then.
        "name": {"first_name": named[0], "last_name": named[1]} if named else None,
        "access": invitations.ACCESS.get(invitation.role, str(invitation.role)),
        # The invitation also makes them a super user (an instance admin): ADR 0023.
        "instance_admin": InstanceAdminInvitation.objects.filter(invitation_id=invitation.pk).exists(),
        "workspace": {"name": invitation.workspace.name, "slug": invitation.workspace.slug},
        "invited_by": (f"{inviter.first_name} {inviter.last_name}".strip() or inviter.display_name) if inviter else "",
        "expires_at": invitations.expires_at(invitation).isoformat(),
        "next": next_step,
        "signed_in_as": signed_in,
        "passwords": passwords_on(),
    }


# ---- joining ------------------------------------------------------------------------------------
def accept(request, invitation, user):
    """Make the user a member of the invitation's workspace with its role, as Plane's join does, and use the
    invitation up. Inside the caller's transaction."""
    workspace = invitation.workspace
    invitation.accepted = True
    invitation.responded_at = timezone.now()
    invitation.save(update_fields=["accepted", "responded_at", "updated_at"])
    membership = WorkspaceMember.objects.filter(workspace=workspace, member=user).first()
    if membership is None:
        WorkspaceMember.objects.create(workspace=workspace, member=user, role=invitation.role)
    else:
        membership.is_active = True
        membership.role = invitation.role
        membership.save(update_fields=["is_active", "role", "updated_at"])
    Profile.objects.filter(user=user).update(last_workspace_id=workspace.id)
    super_admin.grant(invitation, user)
    invitation.delete()
    audit.record(
        workspace,
        user,
        "workspace",
        JOINED,
        "invitation",
        invitation.id,
        f"{user.email} joined the workspace as {invitations.ACCESS.get(invitation.role, invitation.role)}, "
        "from the invitation link",
        after={"email": user.email, "role": invitations.ACCESS.get(invitation.role, invitation.role)},
    )

    def linked():
        from . import logins  # logins imports invitations
        from .permissions import workspace_today

        logins.link_joined(workspace, workspace_today(workspace))
        for path in (f"/api/workspaces/{workspace.slug}/members/", "/api/users/me/workspaces/", "/api/workspaces/"):
            invalidate_cache_directly(path=path, user=False, request=request, multiple=True)

    transaction.on_commit(linked)
    return {"workspace": {"name": workspace.name, "slug": workspace.slug}, "redirect": f"/{workspace.slug}/"}


def join(request, token):
    """The signed-in person joins with the link of an invitation to their own address."""
    if not request.user.is_authenticated:
        raise TeamosError("Sign in first, then open the link again to join.", code="not_signed_in", status=401)
    with transaction.atomic():
        invitation = find(token, lock=True)
        if request.user.email.lower() != invitation.email.lower():
            raise TeamosError(
                f"This invitation is for {invitation.email}, and you are signed in as {request.user.email}. Sign "
                "out, then open the link again and sign in as the invited address.",
                code="other_account",
                status=403,
            )
        return accept(request, invitation, request.user)


# ---- setting up an account ----------------------------------------------------------------------
class InvitedAccount(CredentialAdapter):
    """Plane's own way of making an account (its adapter: the profile, the sign-in fields, its invitations
    workflow), for the invited address, with the password chosen on the link's page, or none when sign-in is
    by code only."""

    def __init__(self, request, email, password, first_name, last_name):
        super().__init__(request=request, provider="email", callback=post_user_auth_workflow)
        self.email = email
        self.code = password
        self.first_name = first_name
        self.last_name = last_name

    def set_user_data(self):
        super().set_user_data(
            {
                "email": self.email,
                "user": {
                    "avatar": "",
                    "first_name": self.first_name,
                    "last_name": self.last_name,
                    "provider_id": "",
                    "is_password_autoset": self.code is None,
                },
            }
        )


def cleaned_name(value, *, required):
    name = " ".join(str(value or "").split())
    if required and not name:
        raise TeamosError(NAME_NEEDED, code="invalid", status=400, fields={"first_name": NAME_NEEDED})
    if len(name) > 255:
        raise TeamosError(NAME_TOO_LONG, code="invalid", status=400, fields={"first_name": NAME_TOO_LONG})
    return name


def set_up(request, token, data):
    """Make the account of the invited address, sign it in, and join the workspace, in one step. The link is
    the proof that its holder reads the mailbox: no code is mailed."""
    if request.user.is_authenticated:
        raise TeamosError(
            "You are already signed in. Sign out first to set up the invited account.",
            code="signed_in",
            status=409,
        )
    password = None
    if passwords_on():
        password = data.get("password")
        if not isinstance(password, str) or not password:
            raise TeamosError(PASSWORD_NEEDED, code="invalid", status=400, fields={"password": PASSWORD_NEEDED})
    with transaction.atomic():
        invitation = find(token, lock=True)
        if User.objects.filter(email__iexact=invitation.email).exists():
            raise TeamosError(
                f"{invitation.email} already has an account. Sign in with it, then open the link again to join.",
                code="has_account",
                status=409,
            )
        # The name the admin typed when inviting; asked here only for an invitation sent without one.
        first_name, last_name = invitations.name_of(invitation) or (
            cleaned_name(data.get("first_name"), required=True),
            cleaned_name(data.get("last_name"), required=False),
        )
        setattr(request, REQUEST_ATTRIBUTE, invitation)
        try:
            user = InvitedAccount(request, invitation.email, password, first_name, last_name).authenticate()
        except AuthenticationException as refused:
            if refused.error_code == AUTHENTICATION_ERROR_CODES["PASSWORD_TOO_WEAK"]:
                raise TeamosError(
                    PASSWORD_WEAK, code="invalid", status=400, fields={"password": PASSWORD_WEAK}
                ) from None
            raise TeamosError(
                f"The account was not made: {refused.error_message}.", code="refused", status=400
            ) from None
        finally:
            delattr(request, REQUEST_ATTRIBUTE)
        answer = accept(request, invitation, user)
    user_login(request=request, user=user, is_app=True)
    if two_factor.held(request):
        # The account is made and has joined; its first sign-in still sets up the second step.
        answer["redirect"] = two_factor.page(request, answer["redirect"])
    return answer
