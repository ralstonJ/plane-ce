# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Plane's workspace settings, but Members, are the super user's (settings_guard.py)."""

import pytest
from rest_framework.test import APIClient

from plane.db.models import Workspace, WorkspaceMember, WorkspaceMemberInvite
from plane.teamos import settings_guard
from plane.teamos.members import SUPER_USER_ONLY

WORKSPACE = "/api/workspaces/harbour/"
WEBHOOKS = "/api/workspaces/harbour/webhooks/"
EXPORTS = "/api/workspaces/harbour/export-issues/"


def signed_in(someone):
    """A client signed in with a session, as the web app is: the middleware reads the session's user."""
    client = APIClient()
    client.force_login(someone)
    return client


def refused(answer, reason):
    assert answer.status_code == 403
    assert answer.json() == {"error": reason, "error_code": SUPER_USER_ONLY}


@pytest.mark.django_db
class TestAnAdminWhoIsNotTheSuperUser:
    def test_cannot_change_or_delete_the_workspace(self, company):
        admin = signed_in(company["admin"])
        refused(admin.patch(WORKSPACE, {"name": "Elsewhere"}, format="json"), settings_guard.GENERAL)
        refused(admin.delete(WORKSPACE), settings_guard.GENERAL)
        assert Workspace.objects.get(slug="harbour").name == "Harbour"

    def test_still_reads_the_workspace(self, company):
        assert signed_in(company["admin"]).get(WORKSPACE).status_code == 200

    def test_cannot_see_or_add_webhooks(self, company):
        admin = signed_in(company["admin"])
        refused(admin.get(WEBHOOKS), settings_guard.WEBHOOKS)
        refused(admin.post(WEBHOOKS, {"url": "https://example.com/hook"}, format="json"), settings_guard.WEBHOOKS)

    def test_cannot_export(self, company):
        refused(signed_in(company["admin"]).get(EXPORTS), settings_guard.EXPORTS)

    def test_still_reads_the_members(self, company):
        assert signed_in(company["admin"]).get("/api/workspaces/harbour/members/").status_code == 200


@pytest.mark.django_db
class TestTheSuperUser:
    def test_changes_the_workspace(self, company):
        WorkspaceMember.objects.filter(member=company["hr"]).update(role=20)
        answer = signed_in(company["hr"]).patch(WORKSPACE, {"name": "Harbour Group"}, format="json")
        assert answer.status_code == 200
        assert Workspace.objects.get(slug="harbour").name == "Harbour Group"

    def test_sees_the_webhooks(self, company):
        WorkspaceMember.objects.filter(member=company["hr"]).update(role=20)
        assert signed_in(company["hr"]).get(WEBHOOKS).status_code == 200


@pytest.mark.django_db
def test_a_member_keeps_what_plane_gives_them(company):
    # Plane lets a member export; the guard is about admins, and leaves the rest to Plane.
    assert signed_in(company["handler"]).get(EXPORTS).status_code != 403  # Plane's own answer (it wants a query)
    assert signed_in(company["handler"]).patch(WORKSPACE, {"name": "X"}, format="json").status_code == 403


INVITATIONS = "/api/workspaces/harbour/invitations/"


@pytest.mark.django_db
class TestInvitations:
    def test_a_member_cannot_invite_and_reads_none(self, company):
        handler = signed_in(company["handler"])
        answer = handler.post(
            INVITATIONS, {"emails": [{"email": "nina@example.com", "role": 15, "first_name": "Nina"}]}, format="json"
        )
        assert answer.status_code == 403
        assert answer.json() == {"error": settings_guard.INVITATIONS, "error_code": settings_guard.ADMIN_ONLY}
        assert not WorkspaceMemberInvite.objects.exists()
        assert handler.get(INVITATIONS).json() == []

    def test_a_member_cannot_cancel_or_change_one(self, company):
        invite = WorkspaceMemberInvite.objects.create(workspace=company["ws"], email="nina@example.com", role=15)
        handler = signed_in(company["handler"])
        assert handler.delete(f"{INVITATIONS}{invite.id}/").status_code == 403
        assert handler.patch(f"{INVITATIONS}{invite.id}/", {"role": 5}, format="json").status_code == 403
        assert WorkspaceMemberInvite.objects.filter(id=invite.id, role=15).exists()

    def test_an_admin_invites_lists_and_cancels(self, company):
        admin = signed_in(company["admin"])
        sent = admin.post(
            INVITATIONS, {"emails": [{"email": "nina@example.com", "role": 15, "first_name": "Nina"}]}, format="json"
        )
        assert sent.status_code == 200
        listed = admin.get(INVITATIONS).json()
        assert [row["email"] for row in listed] == ["nina@example.com"]
        assert admin.delete(f"{INVITATIONS}{listed[0]['id']}/").status_code == 204


MEMBERS = "/api/workspaces/harbour/members/"


@pytest.mark.django_db
class TestWhatTheMembersListShows:
    def test_a_member_sees_names_but_no_email(self, company):
        rows = signed_in(company["handler"]).get(MEMBERS).json()
        assert rows and all("email" not in row["member"] for row in rows)
        assert all("last_login_medium" not in row["member"] for row in rows)
        assert {"display_name", "first_name", "last_name"} <= set(rows[0]["member"])
        assert {"is_active", "created_at"} <= set(rows[0])

    def test_an_admin_sees_the_emails(self, company):
        rows = signed_in(company["admin"]).get(MEMBERS).json()
        assert all("email" in row["member"] for row in rows)
