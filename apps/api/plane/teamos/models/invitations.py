# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""The link in an invitation email, the name of whom it invites (invite_links.py, ADR 0022), and whether it makes
them an instance admin (super_admin.py, ADR 0023)."""

from django.db import models

from ..plane import WorkspaceMemberInvite
from .base import PLANE, WorkspaceModel


class InvitationLink(WorkspaceModel):
    """The token of the link mailed for one of Plane's invitations, kept only as its SHA-256 hash: the token
    itself is in the email and nowhere else. A new email for the invitation replaces the row, so only the
    newest link opens."""

    invitation = models.OneToOneField(WorkspaceMemberInvite, on_delete=models.CASCADE, related_name=PLANE)
    token_hash = models.CharField(max_length=64, unique=True)

    class Meta:
        db_table = "teamos_invitation_link"


class InvitationName(WorkspaceModel):
    """The first and last name an admin typed when inviting someone: the account set up from the invitation
    link takes them, so the invited person is not asked for a name."""

    invitation = models.OneToOneField(WorkspaceMemberInvite, on_delete=models.CASCADE, related_name=PLANE)
    first_name = models.CharField(max_length=255)
    last_name = models.CharField(max_length=255, blank=True, default="")

    class Meta:
        db_table = "teamos_invitation_name"


class InstanceAdminInvitation(WorkspaceModel):
    """An invitation the super admin sent to make someone an instance admin: whoever accepts it joins the workspace
    as an Admin and becomes an instance admin (super_admin.grant)."""

    invitation = models.OneToOneField(WorkspaceMemberInvite, on_delete=models.CASCADE, related_name=PLANE)

    class Meta:
        db_table = "teamos_instance_admin_invitation"
