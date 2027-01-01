# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Sign-up by invitation only, sign-in by unique code (or a password, ADR 0019).

Both rules are Plane's own God mode settings (God mode › Authentication), which a TeamOS installation
sets the first time it starts (teamos/deploy/docker-compose.teamos.yml): "Allow anyone to sign up even
without an invite" off (ENABLE_SIGNUP), "Unique codes" on (ENABLE_MAGIC_LINK_LOGIN), and "Passwords" on
(ENABLE_EMAIL_PASSWORD), which the instance admin may turn off to make codes the only way in. This module
adds what Plane leaves out, in marked lines of Plane's email step
(POST /auth/email-check/, authentication/views/app/check.py) and of its code request
(POST /auth/magic-generate/, authentication/views/app/magic.py):

- While sign-up is by invitation only, Plane refuses an address that has no invitation only once a code
  has been mailed to it and typed, and it lets an account that is in no workspace sign in to nothing.
  refusal() stops both at the email step, with the reason, in the shape of Plane's own "sign up disabled"
  error (so Plane's page stays on the email step; marked lines in its form show the reason in its banner),
  and no code is mailed to them.
- While codes are the only way in, Plane's email step still sends an account that has a password (the
  instance admin, who set one in God mode's setup form) to the password form, which then refuses the
  password. by_code() sends it to the code instead; Plane signs in an account with a password by code too.

Let through as Plane has it: a member of a workspace, an instance admin, an account with an invitation
that has not expired (invitations.py), and anyone already signed in (the change-email dialog asks the
same question). An address with no account and an invitation is told to open the link in the invitation
email, where it sets up its account without a code (INVITATION_LINK, invite_links.py, ADR 0022), and
refuse_new_account() stops Plane making an account any other way, public boards' sign-up included. With
Plane's "Allow anyone to sign up" on, refusal() and refuse_new_account() let everybody through; with
"Passwords" on, by_code() changes nothing.
"""

import os

from rest_framework import status
from rest_framework.response import Response

from . import invitations, invite_links
from .plane import (
    AUTHENTICATION_ERROR_CODES,
    AuthenticationException,
    InstanceAdmin,
    User,
    WorkspaceMember,
    WorkspaceMemberInvite,
    get_configuration_value,
)

INVITATION_EXPIRED = "INVITATION_EXPIRED"
INVITATION_LINK = "INVITATION_LINK"
INVITATION_REQUIRED = "INVITATION_REQUIRED"
NOT_A_MEMBER = "NOT_A_MEMBER"
NOT_A_MEMBER_ANY_MORE = "NOT_A_MEMBER_ANY_MORE"


def _setting(key, default):
    """A God mode setting, as Plane reads it: its row, else the environment, else Plane's default."""
    (value,) = get_configuration_value([{"key": key, "default": os.environ.get(key, default)}])
    return value


def invitation_only():
    """God mode's "Allow anyone to sign up even without an invite" is off."""
    return _setting("ENABLE_SIGNUP", "1") == "0"


def by_code(smtp_configured, magic_login_enabled):
    """Codes are the only way in: "Passwords" off, "Unique codes" on and email set up. Plane's email step
    then must not send anybody to the password form."""
    return smtp_configured and magic_login_enabled and _setting("ENABLE_EMAIL_PASSWORD", "1") == "0"


def reason(email):
    """Why this address goes no further than the email step, as (reason_code, sentence), or None."""
    user = User.objects.filter(email=email).first()
    memberships = WorkspaceMember.objects.filter(member=user, workspace__deleted_at__isnull=True)
    if user and (InstanceAdmin.objects.filter(user=user).exists() or memberships.filter(is_active=True).exists()):
        return None
    waiting = invitations.live(WorkspaceMemberInvite.objects.filter(email=email, workspace__deleted_at__isnull=True))
    if user:
        # An account's accepted invitation has been used: Plane deletes it when an account accepts, and
        # keeps it after a new address signs up with it.
        waiting = waiting.filter(accepted=False)
    newest = waiting.select_related("workspace").order_by("-created_at").first()
    if newest is not None and user:
        return None
    if newest is not None:
        # Someone new sets up their account from the link in the invitation email, which proves they read the
        # mailbox: no code is mailed to them (invite_links.py, ADR 0022).
        return (
            INVITATION_LINK,
            f"{email} was invited on {invitations.day(newest.created_at, newest.workspace)}. Open the link in that "
            "invitation email to set up your account. Can't find it? Ask an admin of the workspace to send it "
            "again.",
        )
    if user and memberships.filter(is_active=False).exists():
        return (
            NOT_A_MEMBER_ANY_MORE,
            f"{email} is no longer an active member of the workspace and cannot sign in. To come back, ask an "
            "admin of the workspace to reactivate this member.",
        )
    expired = invitations.expired_on(email, account=bool(user))
    if expired:
        return (
            INVITATION_EXPIRED,
            f"The invitation for {email} expired on {expired}. Invitations are valid for {invitations.VALID_DAYS} "
            f"days: {invitations.SEND_IT_AGAIN}.",
        )
    if user:
        return (
            NOT_A_MEMBER,
            f"{email} has an account, but it is not a member of a workspace and has not been invited. "
            "Ask an admin of the workspace to invite this address.",
        )
    return (
        INVITATION_REQUIRED,
        f"{email} has not been invited. New accounts are created by invitation only: ask an admin of the "
        "workspace to invite this address, then sign up with it.",
    )


def refusal(request, email):
    """None when this address may go on; else Plane's "sign up disabled" answer (400), with the reason in
    `error` and its code in `reason_code`."""
    if not invitation_only() or request.user.is_authenticated:
        return None
    why = reason(email)
    if why is None:
        return None
    code, sentence = why
    refused = AuthenticationException(
        error_code=AUTHENTICATION_ERROR_CODES["SIGNUP_DISABLED"],
        error_message="SIGNUP_DISABLED",
        payload={"email": email},
    ).get_error_dict()
    return Response({**refused, "error": sentence, "reason_code": code}, status=status.HTTP_400_BAD_REQUEST)


def refuse_new_account(request, email):
    """Raise Plane's "sign up disabled" for a new account that is not being set up from an invitation link,
    while sign-up is by invitation only. Plane's sign-up check calls it first (a marked line in
    authentication/adapter/base.py), so no way of signing up (a password, a code, an identity provider) makes
    an account without the link that proves the address (invite_links.py, ADR 0022)."""
    if not invitation_only():
        return
    invitation = getattr(request, invite_links.REQUEST_ATTRIBUTE, None)
    if invitation is not None and invitation.email.lower() == (email or "").lower():
        return
    why = reason(email)
    raise AuthenticationException(
        error_code=AUTHENTICATION_ERROR_CODES["SIGNUP_DISABLED"],
        error_message="SIGNUP_DISABLED",
        payload={"email": email, **({"error": why[1], "reason_code": why[0]} if why else {})},
    )
