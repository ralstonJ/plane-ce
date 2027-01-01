# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Changes on Plane's workspace settings pages go to the audit trail (settings_log.py)."""

from unittest.mock import patch

import pytest
from rest_framework.test import APIClient

from plane.db.models import Webhook, WorkspaceMember, WorkspaceMemberInvite
from plane.teamos.models import Audit

WORKSPACE = "/api/workspaces/harbour/"
WEBHOOKS = "/api/workspaces/harbour/webhooks/"


def signed_in(someone):
    """A session, as the web app signs in: the middleware reads the session's user."""
    client = APIClient()
    client.force_login(someone)
    return client


@pytest.fixture
def boss(company):
    """The super user: the instance admin, an admin of the workspace."""
    WorkspaceMember.objects.filter(workspace=company["ws"], member=company["hr"]).update(role=20)
    return signed_in(company["hr"])


def only(action):
    row = Audit.objects.get(action=action)
    assert row.area == "workspace"
    return row


@pytest.mark.django_db
class TestGeneral:
    def test_a_change_is_written_with_before_and_after(self, company, boss):
        answer = boss.patch(WORKSPACE, {"name": "Harbour Ltd", "timezone": "Europe/London"}, format="json")
        assert answer.status_code == 200, answer.json()
        row = only("general_changed")
        assert row.actor_user_id == company["hr"].id
        assert row.summary == (
            'Changed the workspace\'s General settings: Name from "Harbour" to "Harbour Ltd"; Time zone from "UTC" '
            'to "Europe/London"'
        )
        assert row.before == {"name": "Harbour", "timezone": "UTC"}
        assert row.after == {"name": "Harbour Ltd", "timezone": "Europe/London"}

    def test_saving_without_a_change_writes_nothing(self, boss):
        assert boss.patch(WORKSPACE, {"name": "Harbour"}, format="json").status_code == 200
        assert not Audit.objects.filter(action="general_changed").exists()

    def test_a_refused_change_writes_nothing(self, company):
        assert signed_in(company["admin"]).patch(WORKSPACE, {"name": "X"}, format="json").status_code == 403
        assert not Audit.objects.filter(area="workspace").exists()

    def test_reading_writes_nothing(self, boss):
        assert boss.get(WORKSPACE).status_code == 200
        assert not Audit.objects.filter(area="workspace").exists()


@pytest.mark.django_db
class TestMembers:
    def test_deactivating_a_member(self, company, boss):
        membership = WorkspaceMember.objects.get(workspace=company["ws"], member=company["newcomer"])
        assert boss.delete(f"{WORKSPACE}members/{membership.id}/").status_code == 204
        row = only("member_deactivated")
        assert row.summary == "Deactivated newcomer@example.com (Member) in the workspace"
        assert row.before["is_active"] is True and row.after["is_active"] is False

    def test_leaving(self, company):
        assert signed_in(company["newcomer"]).post(f"{WORKSPACE}members/leave/").status_code == 204
        assert only("member_left").summary == "newcomer@example.com left the workspace"


@pytest.mark.django_db
class TestInvitations:
    def test_inviting_with_plane_s_form(self, company):
        admin = signed_in(company["admin"])
        with patch("plane.app.views.workspace.invite.workspace_invitation.delay"):
            answer = admin.post(
                f"{WORKSPACE}invitations/",
                {
                    "emails": [
                        {"email": "nina@example.com", "role": 15, "first_name": "Nina"},
                        {"email": "omar@example.com", "role": 5, "first_name": "Omar"},
                    ]
                },
                format="json",
            )
        assert answer.status_code == 200, answer.json()
        assert sorted(Audit.objects.filter(action="invitation_sent").values_list("summary", flat=True)) == [
            "Invited nina@example.com to the workspace as Member",
            "Invited omar@example.com to the workspace as Guest",
        ]

    def test_changing_an_invitation_s_role(self, company, boss):
        invitation = WorkspaceMemberInvite.objects.create(
            workspace=company["ws"], email="nina@example.com", token="t", role=5
        )
        assert boss.patch(f"{WORKSPACE}invitations/{invitation.id}/", {"role": 15}, format="json").status_code == 200
        assert (
            only("invitation_role_changed").summary == "Changed the invitation to nina@example.com from Guest to Member"
        )


@pytest.mark.django_db
class TestWebhooks:
    def test_added_changed_given_a_new_key_and_removed(self, boss):
        answer = boss.post(WEBHOOKS, {"url": "https://example.com/hook", "issue": True}, format="json")
        assert answer.status_code == 201, answer.json()
        hook = Webhook.objects.get(url="https://example.com/hook")
        added = only("webhook_added")
        assert added.summary == "Added the webhook to https://example.com/hook"
        assert added.after["events"] == ["Work items"]
        assert "secret" not in str(added.after)

        assert boss.patch(f"{WEBHOOKS}{hook.id}/", {"is_active": False}, format="json").status_code == 200
        changed = only("webhook_changed")
        assert changed.summary == "Changed the webhook to https://example.com/hook: on or off"
        assert changed.before == {"is_active": True} and changed.after == {"is_active": False}

        assert boss.post(f"{WEBHOOKS}{hook.id}/regenerate/").status_code == 200
        regenerated = only("webhook_secret_regenerated")
        assert regenerated.summary == "Generated a new secret key for the webhook to https://example.com/hook"
        assert regenerated.after is None

        assert boss.delete(f"{WEBHOOKS}{hook.id}/").status_code == 204
        assert only("webhook_removed").summary == "Removed the webhook to https://example.com/hook"


@pytest.mark.django_db
class TestExports:
    def test_an_export_is_written(self, boss):
        with patch("plane.app.views.exporter.base.issue_export_task.delay"):
            answer = boss.post(f"{WORKSPACE}export-issues/", {"provider": "csv"}, format="json")
        assert answer.status_code == 200, answer.json()
        assert only("work_items_exported").summary == "Exported the work items of all their projects as CSV"
