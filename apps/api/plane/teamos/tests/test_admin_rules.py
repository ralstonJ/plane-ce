# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Only the super user (the instance admin) invites an admin, makes or unmakes one, removes one and brings one
back (members.py): every way in to each of these rules.

Most of these rules are marked lines in Plane's views, and Plane's own tests run with them switched off
(plane_tests.py). So these are the tests that fail when a merge of a Plane release loses one of those lines.

In Harbour the HR officer is the instance admin, and `admin` is an admin of the workspace who is not."""

from unittest.mock import patch

import pytest
from rest_framework.test import APIClient

from plane.db.models import APIToken, User, WorkspaceMember, WorkspaceMemberInvite
from plane.teamos.members import (
    ADMIN_REACTIVATE_LOCKED,
    ADMIN_REMOVE_LOCKED,
    ADMIN_ROLE_LOCKED,
    INVITE_ADMIN,
    PROMOTE_ADMIN,
)
from plane.teamos.models import Audit

from .harbour import client_for, make_workspace_admin, user

WEB = "/api/workspaces/harbour/invitations/"
KEY = "/api/v1/workspaces/harbour/invitations/"
MEMBERS = "/api/workspaces/harbour/members/"
PEOPLE = "/api/teamos/workspaces/harbour/people/"
ADD_MEMBER = f"{PEOPLE}invite/"
MAIL_INVITATION = "plane.bgtasks.workspace_invitation_task.workspace_invitation.delay"
NEW = "nia@example.com"


def answer(response):
    return response.status_code, response.json()


def super_user_only(message):
    return 403, {"error": message, "error_code": "SUPER_USER_ONLY"}


def with_key(someone):
    """A client of Plane's public API, with a key of this person's."""
    token = APIToken.objects.create(user=someone, label="test", user_type=0)
    client = APIClient()
    client.credentials(HTTP_X_API_KEY=token.token)
    return client


def super_user(company):
    """The instance admin, made an admin of the workspace too: Plane lets only its admins invite, change roles
    and use the invitations of the public API."""
    make_workspace_admin(company["ws"], company["hr"])
    return company["hr"]


def invitation(company):
    """An invitation as a member, sent and not yet accepted."""
    return WorkspaceMemberInvite.objects.create(workspace=company["ws"], email=NEW, token="a-token", role=15)


def membership(company, who):
    return WorkspaceMember.objects.get(workspace=company["ws"], member=company[who])


def remove(company, who):
    """As Plane does when a member is removed or leaves: the membership is saved, switched off."""
    row = membership(company, who)
    row.is_active = False
    row.save()
    return row


def reactivate(company, someone, who="admin"):
    url = f"/api/teamos/workspaces/harbour/members/{someone.id}/reactivate/"
    return client_for(company[who]).post(url, {}, format="json")


@pytest.mark.django_db
class TestInvitingAnAdmin:
    """Six ways in: Plane's invite form and its change of a sent invitation, the same two with a key of the
    public API, and TeamOS's Add member form and its add of one person to the org chart. Each request is one the
    super user sends with success, so a refusal here is this rule's and no other."""

    def test_plane_s_invite_form_invites_an_admin_for_the_super_user_only(self, company):
        body = {"emails": [{"email": NEW, "role": 20, "first_name": "Nia"}]}
        with patch(MAIL_INVITATION) as mail:
            refused = client_for(company["admin"]).post(WEB, body, format="json")
            assert answer(refused) == super_user_only(INVITE_ADMIN)
            assert not WorkspaceMemberInvite.objects.exists()
            mail.assert_not_called()
            assert client_for(super_user(company)).post(WEB, body, format="json").status_code == 200
        assert WorkspaceMemberInvite.objects.get(email=NEW).role == 20

    def test_only_the_super_user_makes_a_sent_invitation_an_admin_s(self, company):
        sent = invitation(company)
        changed = client_for(company["admin"]).patch(f"{WEB}{sent.id}/", {"role": 20}, format="json")
        assert answer(changed) == super_user_only(INVITE_ADMIN)
        sent.refresh_from_db()
        assert sent.role == 15
        assert client_for(super_user(company)).patch(f"{WEB}{sent.id}/", {"role": 20}, format="json").status_code == 200
        sent.refresh_from_db()
        assert sent.role == 20

    def test_a_key_invites_an_admin_for_the_super_user_only(self, company):
        body = {"email": NEW, "role": 20}
        refused = with_key(company["admin"]).post(KEY, body, format="json")
        assert answer(refused) == super_user_only(INVITE_ADMIN)
        assert not WorkspaceMemberInvite.objects.exists()
        assert with_key(super_user(company)).post(KEY, body, format="json").status_code == 201
        assert WorkspaceMemberInvite.objects.get(email=NEW).role == 20

    def test_with_a_key_too_only_the_super_user_makes_a_sent_invitation_an_admin_s(self, company):
        sent = invitation(company)
        changed = with_key(company["admin"]).patch(f"{KEY}{sent.id}/", {"role": 20}, format="json")
        assert answer(changed) == super_user_only(INVITE_ADMIN)
        sent.refresh_from_db()
        assert sent.role == 15
        assert with_key(super_user(company)).patch(f"{KEY}{sent.id}/", {"role": 20}, format="json").status_code == 200
        sent.refresh_from_db()
        assert sent.role == 20

    def test_the_add_member_form_invites_an_admin_for_the_super_user_only(self, company):
        body = {"people": [{"email": NEW, "invite_role": 20, "full_name": "Nia Okafor"}]}
        with patch(MAIL_INVITATION):
            refused = client_for(company["admin"]).post(ADD_MEMBER, body, format="json")
            assert refused.status_code == 403
            assert refused.json()["error"] == f"{NEW}: {INVITE_ADMIN}"
            assert not WorkspaceMemberInvite.objects.exists()
            assert client_for(super_user(company)).post(ADD_MEMBER, body, format="json").status_code == 201
        assert WorkspaceMemberInvite.objects.get(email=NEW).role == 20

    def test_adding_one_person_to_the_chart_invites_an_admin_for_the_super_user_only(self, company):
        body = {"email": NEW, "invite_role": 20, "full_name": "Nia Okafor", "role_id": str(company["handler_role"].id)}
        with patch(MAIL_INVITATION):
            refused = client_for(company["admin"]).post(PEOPLE, body, format="json")
            assert refused.status_code == 403
            assert refused.json()["error"] == INVITE_ADMIN
            assert not WorkspaceMemberInvite.objects.exists()
            assert client_for(super_user(company)).post(PEOPLE, body, format="json").status_code == 201
        assert WorkspaceMemberInvite.objects.get(email=NEW).role == 20


@pytest.mark.django_db
class TestAKeyInvitingSomeoneAlreadyIn:
    """Plane's invite form names an address that is a member's or is invited already (test_invitations.py); the
    public API does too."""

    def test_a_member_s_address_is_named_and_nothing_is_sent(self, company):
        sent = with_key(company["admin"]).post(KEY, {"email": "handler@example.com", "role": 15}, format="json")
        assert sent.status_code == 409
        assert sent.json()["error_code"] == "ALREADY_MEMBER_OR_INVITED"
        assert sent.json()["members"] == ["handler@example.com"]
        assert not WorkspaceMemberInvite.objects.exists()

    def test_an_address_invited_already_is_named_whatever_its_capitals(self, company):
        invitation(company)
        sent = with_key(company["admin"]).post(KEY, {"email": "Nia@Example.com", "role": 15}, format="json")
        assert sent.status_code == 409
        assert sent.json()["invited"] == [NEW]
        assert WorkspaceMemberInvite.objects.count() == 1


@pytest.mark.django_db
class TestAnAdminsRole:
    def test_another_admin_makes_no_member_an_admin(self, company):
        handler = membership(company, "handler")
        changed = client_for(company["admin"]).patch(f"{MEMBERS}{handler.id}/", {"role": 20}, format="json")
        assert answer(changed) == super_user_only(PROMOTE_ADMIN)
        handler.refresh_from_db()
        assert handler.role == 15

    def test_another_admin_does_not_change_an_admin_s_role(self, company):
        make_workspace_admin(company["ws"], company["head"])
        head = membership(company, "head")
        changed = client_for(company["admin"]).patch(f"{MEMBERS}{head.id}/", {"role": 15}, format="json")
        assert answer(changed) == super_user_only(ADMIN_ROLE_LOCKED)
        head.refresh_from_db()
        assert head.role == 20

    def test_a_role_the_super_user_changes_is_in_the_audit_trail(self, company):
        handler = membership(company, "handler")
        changed = client_for(super_user(company)).patch(f"{MEMBERS}{handler.id}/", {"role": 5}, format="json")
        assert changed.status_code == 200
        row = Audit.objects.get(action="member_role_changed")
        assert row.summary == "Changed the role of handler@example.com from member to guest"
        assert row.actor_user_id == company["hr"].id


@pytest.mark.django_db
class TestRemovingAnAdmin:
    def test_only_the_super_user_removes_an_admin(self, company):
        make_workspace_admin(company["ws"], company["head"])
        head = membership(company, "head")
        refused = client_for(company["admin"]).delete(f"{MEMBERS}{head.id}/")
        assert answer(refused) == super_user_only(ADMIN_REMOVE_LOCKED)
        head.refresh_from_db()
        assert head.is_active
        assert client_for(super_user(company)).delete(f"{MEMBERS}{head.id}/").status_code == 204
        head.refresh_from_db()
        assert not head.is_active


@pytest.mark.django_db
class TestBringingAMemberBack:
    """members.reactivate(): each refusal leaves the membership as it was."""

    def test_a_member_who_is_no_admin_brings_nobody_back(self, company):
        gone = remove(company, "handler")
        refused = reactivate(company, company["handler"], who="head")
        assert answer(refused) == (
            403,
            {"error": "Only an admin of the workspace can reactivate a member.", "code": "not_allowed"},
        )
        gone.refresh_from_db()
        assert not gone.is_active

    def test_someone_who_was_never_a_member_is_not_found(self, company):
        refused = reactivate(company, user("stranger"))
        assert answer(refused) == (
            404,
            {"error": "This person was never a member of the workspace.", "code": "not_found"},
        )
        assert not WorkspaceMember.objects.filter(member__username="stranger").exists()

    def test_an_active_member_is_not_brought_back_again(self, company):
        refused = reactivate(company, company["handler"])
        assert answer(refused) == (
            409,
            {"error": "handler@example.com is already an active member of the workspace.", "code": "conflict"},
        )

    def test_only_the_super_user_brings_back_an_admin(self, company):
        make_workspace_admin(company["ws"], company["handler"])
        gone = remove(company, "handler")
        refused = reactivate(company, company["handler"])
        assert answer(refused) == (403, {"error": ADMIN_REACTIVATE_LOCKED, "code": "not_allowed"})
        gone.refresh_from_db()
        assert not gone.is_active
        super_user(company)
        assert reactivate(company, company["handler"], who="hr").status_code == 200
        gone.refresh_from_db()
        assert gone.is_active and gone.role == 20

    def test_an_account_switched_off_in_god_mode_is_not_brought_back(self, company):
        gone = remove(company, "handler")
        User.objects.filter(pk=company["handler"].pk).update(is_active=False)
        refused = reactivate(company, company["handler"])
        assert answer(refused) == (
            409,
            {
                "error": "The account of handler@example.com is deactivated in God mode. Ask the instance admin to "
                "turn it back on first.",
                "code": "conflict",
            },
        )
        gone.refresh_from_db()
        assert not gone.is_active

    def test_a_member_brought_back_is_in_the_audit_trail(self, company):
        gone = remove(company, "handler")
        assert reactivate(company, company["handler"]).status_code == 200
        gone.refresh_from_db()
        assert gone.is_active
        row = Audit.objects.get(action="member_reactivated")
        assert row.summary == "Reactivated handler@example.com in the workspace"
        assert row.actor_user_id == company["admin"].id
