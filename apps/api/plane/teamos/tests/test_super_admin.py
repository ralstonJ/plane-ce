# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""The super admin: made from plane.env at start, the only one who invites another instance admin, and never removed
(super_admin.py, ADR 0023)."""

from unittest.mock import patch

import pytest
from django.core.cache import cache
from django.core.management import call_command
from django.test import Client
from django.utils import timezone
from rest_framework.test import APIClient

from plane.db.models import User, Workspace, WorkspaceMember, WorkspaceMemberInvite
from plane.license.models import Instance, InstanceAdmin, InstanceConfiguration
from plane.teamos import invite_links, super_admin
from plane.teamos.models import Audit, Department, InstanceAdminInvitation, Level, Role

PROVIDER = "provider@teamos.invalid"
PASSWORD = "Harbour-Lights-42!"
CUSTOMER = "customer@teamos.invalid"
MAIL_INVITATION = "plane.bgtasks.workspace_invitation_task.workspace_invitation.delay"


@pytest.fixture(autouse=True)
def fresh_cache():
    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def env(monkeypatch):
    """plane.env with the super admin's address and password, and no name."""
    monkeypatch.setenv("TEAMOS_ADMIN_EMAIL", f" {PROVIDER.upper()} ")
    monkeypatch.setenv("TEAMOS_ADMIN_PASSWORD", PASSWORD)
    monkeypatch.delenv("TEAMOS_ADMIN_FIRST_NAME", raising=False)
    monkeypatch.delenv("TEAMOS_ADMIN_LAST_NAME", raising=False)


@pytest.fixture
def instance(db):
    """A new installation nobody has set up, with sign-up by invitation only and passwords on."""
    Instance.objects.all().delete()
    made = Instance.objects.create(
        instance_name="",
        instance_id="teamos-test",
        current_version="0",
        last_checked_at=timezone.now(),
        is_setup_done=False,
    )
    for key, value in {
        "ENABLE_SIGNUP": "0",
        "ENABLE_MAGIC_LINK_LOGIN": "1",
        "ENABLE_EMAIL_PASSWORD": "1",
        "EMAIL_HOST": "mail.invalid",
    }.items():
        InstanceConfiguration.objects.update_or_create(key=key, defaults={"value": value})
    return made


@pytest.fixture
def provider(env, instance):
    assert super_admin.ensure() == super_admin.CREATED
    return User.objects.get(email=PROVIDER)


@pytest.fixture
def company(provider):
    made = Workspace.objects.create(name="Harbour Claims", slug="harbour", owner=provider)
    WorkspaceMember.objects.create(workspace=made, member=provider, role=20)
    return made


@pytest.fixture
def other_admin(company, instance):
    """An instance admin who is not the super admin (a customer's super user)."""
    user = User.objects.create(email="other@teamos.invalid", username="other", first_name="Otto")
    WorkspaceMember.objects.create(workspace=company, member=user, role=20)
    InstanceAdmin.objects.create(user=user, instance=instance)
    return user


def as_user(user):
    client = APIClient(HTTP_USER_AGENT="Mozilla/5.0 (pytest)")
    client.force_authenticate(user=user)
    return client


def invite_form(client, rows):
    with patch(MAIL_INVITATION) as mail:
        answer = client.post("/api/workspaces/harbour/invitations/", {"emails": rows}, format="json")
    return answer, mail


def super_user_row(role=20, email=CUSTOMER):
    return {"email": email, "role": role, "first_name": "Cleo", "last_name": "Customer", "instance_admin": True}


@pytest.mark.django_db
class TestMadeFromPlaneEnv:
    def test_it_is_made_with_the_password_and_god_mode_counts_as_set_up(self, env, instance):
        assert super_admin.ensure() == super_admin.CREATED
        user = User.objects.get(email=PROVIDER)
        assert user.check_password(PASSWORD) and not user.is_password_autoset and user.is_active
        assert user.first_name == "provider"
        assert InstanceAdmin.objects.filter(user=user).exists()
        instance.refresh_from_db()
        assert instance.is_setup_done

    def test_the_name_comes_from_plane_env_when_set(self, env, instance, monkeypatch):
        monkeypatch.setenv("TEAMOS_ADMIN_FIRST_NAME", "Pat")
        monkeypatch.setenv("TEAMOS_ADMIN_LAST_NAME", "Provider")
        super_admin.ensure()
        assert User.objects.filter(email=PROVIDER, first_name="Pat", last_name="Provider").exists()

    def test_a_later_start_changes_nothing_not_even_a_new_password(self, provider, monkeypatch):
        provider.set_password("Changed-In-The-App-99!")
        provider.save()
        monkeypatch.setenv("TEAMOS_ADMIN_PASSWORD", "Another-Env-Password-77!")
        assert super_admin.ensure() == super_admin.ALREADY
        provider.refresh_from_db()
        assert provider.check_password("Changed-In-The-App-99!")
        assert InstanceAdmin.objects.filter(user=provider).count() == 1

    def test_an_account_already_there_is_made_admin_and_keeps_its_password(self, env, instance):
        user = User.objects.create(email=PROVIDER, username="there")
        user.set_password("Their-Own-Password-55!")
        user.save()
        assert super_admin.ensure() == super_admin.MADE_ADMIN
        user.refresh_from_db()
        assert user.check_password("Their-Own-Password-55!")
        assert InstanceAdmin.objects.filter(user=user).exists()

    def test_an_account_once_removed_as_instance_admin_is_made_one_again(self, env, instance):
        user = User.objects.create(email=PROVIDER, username="there")
        InstanceAdmin.objects.create(user=user, instance=instance).delete()  # Plane's removal: a soft delete
        assert super_admin.ensure() == super_admin.MADE_ADMIN
        assert InstanceAdmin.objects.filter(user=user).count() == 1

    @pytest.mark.parametrize("missing", ["TEAMOS_ADMIN_EMAIL", "TEAMOS_ADMIN_PASSWORD"])
    def test_either_missing_makes_nothing_and_the_log_says_why(self, env, instance, monkeypatch, caplog, missing):
        monkeypatch.setenv(missing, "")
        assert super_admin.ensure() == super_admin.NOT_SET
        assert not InstanceAdmin.objects.exists() and not User.objects.filter(email=PROVIDER).exists()
        assert "no super admin was made" in caplog.text

    def test_a_setting_that_is_not_an_address_makes_nothing(self, env, instance, monkeypatch):
        monkeypatch.setenv("TEAMOS_ADMIN_EMAIL", "not an address")
        assert super_admin.ensure() == super_admin.BAD_EMAIL
        assert not InstanceAdmin.objects.exists()

    def test_a_weak_password_makes_nothing_and_is_never_logged(self, env, instance, monkeypatch, caplog):
        monkeypatch.setenv("TEAMOS_ADMIN_PASSWORD", "password1")
        assert super_admin.ensure() == super_admin.WEAK_PASSWORD
        assert not User.objects.filter(email=PROVIDER).exists()
        assert "password1" not in caplog.text

    def test_the_password_is_never_logged(self, env, instance, caplog):
        super_admin.ensure()
        assert PASSWORD not in caplog.text

    def test_the_command_runs_it_and_never_fails_the_start(self, env, instance, capsys):
        call_command("teamos_super_admin")
        assert "made from plane.env" in capsys.readouterr().out
        with patch.object(super_admin, "ensure", side_effect=RuntimeError("boom")):
            call_command("teamos_super_admin")
        assert "No super admin was made" in capsys.readouterr().out

    def test_god_mode_s_setup_form_is_then_closed(self, provider):
        answer = Client(HTTP_USER_AGENT="Mozilla/5.0").post(
            "/api/instances/admins/sign-up/",
            {"email": "someone@teamos.invalid", "password": PASSWORD, "first_name": "Sam"},
        )
        assert answer.status_code == 302 and "ADMIN_ALREADY_EXIST" in answer.url
        assert InstanceAdmin.objects.count() == 1

    def test_the_members_page_names_the_super_admin(self, company, other_admin):
        answer = as_user(other_admin).get("/api/teamos/workspaces/harbour/instance-admins/").json()
        assert answer["super_admin_ids"] == [str(User.objects.get(email=PROVIDER).id)]
        assert answer["is_super_admin"] is False
        assert as_user(company.owner).get("/api/teamos/workspaces/harbour/instance-admins/").json()["is_super_admin"]


@pytest.mark.django_db
class TestInvitingASuperUser:
    def test_the_super_admin_invites_one(self, company, provider):
        answer, mail = invite_form(as_user(provider), [super_user_row()])
        assert answer.status_code == 200, answer.content
        invitation = WorkspaceMemberInvite.objects.get(email=CUSTOMER)
        assert InstanceAdminInvitation.objects.filter(invitation=invitation).exists()
        mail.assert_called_once()

    def test_a_row_without_the_tick_is_an_ordinary_invitation(self, company, provider):
        answer, _ = invite_form(as_user(provider), [{**super_user_row(), "instance_admin": False}])
        assert answer.status_code == 200
        assert not InstanceAdminInvitation.objects.exists()

    def test_another_instance_admin_may_not(self, company, other_admin):
        answer, mail = invite_form(as_user(other_admin), [super_user_row()])
        assert answer.status_code == 403
        assert answer.json()["error"] == super_admin.INVITE_REFUSED
        mail.assert_not_called()
        assert not WorkspaceMemberInvite.objects.filter(email=CUSTOMER).exists()

    def test_a_super_user_is_invited_as_admin_only(self, company, provider):
        answer, _ = invite_form(as_user(provider), [super_user_row(role=15)])
        assert answer.status_code == 400
        assert CUSTOMER in answer.json()["error"]
        assert not WorkspaceMemberInvite.objects.filter(email=CUSTOMER).exists()

    def test_the_link_page_says_so(self, company, provider):
        invite_form(as_user(provider), [super_user_row()])
        token = invite_links.new_path(WorkspaceMemberInvite.objects.get(email=CUSTOMER)).removeprefix(invite_links.PATH)
        body = APIClient().post("/api/teamos/invite/", {"token": token}, format="json").json()
        assert body["instance_admin"] is True and body["access"] == "Admin"

    def test_setting_up_from_the_link_makes_an_instance_admin(self, company, provider):
        invite_form(as_user(provider), [super_user_row()])
        token = invite_links.new_path(WorkspaceMemberInvite.objects.get(email=CUSTOMER)).removeprefix(invite_links.PATH)
        answer = APIClient(HTTP_USER_AGENT="Mozilla/5.0 (pytest)").post(
            "/api/teamos/invite/set-up/", {"token": token, "password": PASSWORD}, format="json"
        )
        assert answer.status_code == 200, answer.content
        customer = User.objects.get(email=CUSTOMER)
        assert InstanceAdmin.objects.filter(user=customer).exists()
        assert WorkspaceMember.objects.get(workspace=company, member=customer).role == 20
        assert Audit.objects.filter(action=super_admin.GRANTED).exists()
        assert not super_admin.is_super_admin(customer.id)

    def test_an_ordinary_invitation_makes_no_instance_admin(self, company, provider):
        invite_form(as_user(provider), [{**super_user_row(), "instance_admin": False}])
        token = invite_links.new_path(WorkspaceMemberInvite.objects.get(email=CUSTOMER)).removeprefix(invite_links.PATH)
        APIClient(HTTP_USER_AGENT="Mozilla/5.0 (pytest)").post(
            "/api/teamos/invite/set-up/", {"token": token, "password": PASSWORD}, format="json"
        )
        assert not InstanceAdmin.objects.filter(user__email=CUSTOMER).exists()

    def test_accepting_from_plane_s_list_of_invitations_makes_one_too(self, company, provider):
        invite_form(as_user(provider), [super_user_row()])
        invitation = WorkspaceMemberInvite.objects.get(email=CUSTOMER)
        customer = User.objects.create(email=CUSTOMER, username="customer")
        answer = as_user(customer).post(
            "/api/users/me/workspaces/invitations/", {"invitations": [str(invitation.id)]}, format="json"
        )
        assert answer.status_code == 204
        assert InstanceAdmin.objects.filter(user=customer).exists()

    def test_a_role_changed_below_admin_drops_the_super_user_mark(self, company, provider):
        invite_form(as_user(provider), [super_user_row()])
        invitation = WorkspaceMemberInvite.objects.get(email=CUSTOMER)
        answer = as_user(provider).patch(
            f"/api/workspaces/harbour/invitations/{invitation.id}/", {"role": 15}, format="json"
        )
        assert answer.status_code == 200, answer.content
        assert not InstanceAdminInvitation.objects.filter(invitation=invitation).exists()
        customer = User.objects.create(email=CUSTOMER, username="customer")
        as_user(customer).post(
            "/api/users/me/workspaces/invitations/", {"invitations": [str(invitation.id)]}, format="json"
        )
        assert WorkspaceMember.objects.get(workspace=company, member=customer).role == 15
        assert not InstanceAdmin.objects.filter(user=customer).exists()

    def test_a_marked_invitation_not_as_admin_grants_nothing(self, company, provider):
        """However the mark and the role came apart, joining as Member makes no instance admin."""
        invite_form(as_user(provider), [super_user_row()])
        invitation = WorkspaceMemberInvite.objects.get(email=CUSTOMER)
        WorkspaceMemberInvite.objects.filter(pk=invitation.pk).update(role=15)
        invitation.refresh_from_db()
        customer = User.objects.create(email=CUSTOMER, username="customer")
        assert super_admin.grant(invitation, customer) is False
        assert not InstanceAdmin.objects.filter(user=customer).exists()

    def test_a_removed_instance_admin_invited_again_is_made_one_again(self, company, provider, instance):
        customer = User.objects.create(email=CUSTOMER, username="customer")
        InstanceAdmin.objects.create(user=customer, instance=instance).delete()  # Plane's removal: a soft delete
        invite_form(as_user(provider), [super_user_row()])
        invitation = WorkspaceMemberInvite.objects.get(email=CUSTOMER)
        answer = as_user(customer).post(
            "/api/users/me/workspaces/invitations/", {"invitations": [str(invitation.id)]}, format="json"
        )
        assert answer.status_code == 204, answer.content
        assert InstanceAdmin.objects.filter(user=customer).count() == 1

    def test_resend_keeps_it_a_super_user_invitation(self, company, provider):
        invite_form(as_user(provider), [super_user_row()])
        old = WorkspaceMemberInvite.objects.get(email=CUSTOMER)
        with patch(MAIL_INVITATION):
            answer = as_user(provider).post(f"/api/teamos/workspaces/harbour/invitations/{old.id}/resend/")
        assert answer.status_code == 200
        new = WorkspaceMemberInvite.objects.get(email=CUSTOMER)
        assert new.pk != old.pk and InstanceAdminInvitation.objects.filter(invitation=new).exists()


def add_member_form(client, rows):
    """TeamOS's Members › Add member (people/invite/)."""
    with patch(MAIL_INVITATION) as mail:
        answer = client.post("/api/teamos/workspaces/harbour/people/invite/", {"people": rows}, format="json")
    return answer, mail


def add_member_row(access=20, **extra):
    return {"email": CUSTOMER, "invite_role": access, "full_name": "Cleo Customer", "instance_admin": True, **extra}


@pytest.mark.django_db
class TestAddMemberForm:
    """The same rules in the Add member form of TeamOS, which places the person in the chart too."""

    @pytest.fixture
    def role(self, company):
        department = Department.objects.create(workspace=company, name="Claims")
        level = Level.objects.create(workspace=company, name="Head", rank=1)
        return Role.objects.create(workspace=company, department=department, level=level, name="Head of claims")

    def test_the_super_admin_invites_one_placed_in_the_chart(self, company, provider, role):
        answer, _ = add_member_form(as_user(provider), [add_member_row(role_id=str(role.id))])
        assert answer.status_code == 201, answer.content
        invitation = WorkspaceMemberInvite.objects.get(email=CUSTOMER)
        assert InstanceAdminInvitation.objects.filter(invitation=invitation).exists()
        assert "as a super user" in Audit.objects.get(entity_type="invitation", entity_id=invitation.id).summary

    def test_the_super_admin_invites_one_without_a_place(self, company, provider):
        answer, _ = add_member_form(as_user(provider), [add_member_row()])
        assert answer.status_code == 201, answer.content
        assert InstanceAdminInvitation.objects.filter(invitation__email=CUSTOMER).exists()

    def test_without_the_tick_it_is_an_ordinary_invitation(self, company, provider):
        answer, _ = add_member_form(as_user(provider), [add_member_row(instance_admin=False)])
        assert answer.status_code == 201
        assert not InstanceAdminInvitation.objects.exists()

    def test_another_instance_admin_may_not(self, company, other_admin, role):
        answer, mail = add_member_form(as_user(other_admin), [add_member_row(role_id=str(role.id))])
        assert answer.status_code == 403
        assert super_admin.INVITE_REFUSED in answer.json()["error"]
        mail.assert_not_called()
        assert not WorkspaceMemberInvite.objects.filter(email=CUSTOMER).exists()

    def test_a_super_user_is_invited_as_admin_only(self, company, provider):
        answer, _ = add_member_form(as_user(provider), [add_member_row(access=15)])
        assert answer.status_code == 400
        assert "Admin" in answer.json()["error"]
        assert not WorkspaceMemberInvite.objects.filter(email=CUSTOMER).exists()


@pytest.mark.django_db
class TestPlaneSOwnApi:
    def test_only_the_super_admin_makes_an_instance_admin(self, company, other_admin):
        someone = User.objects.create(email="someone@teamos.invalid", username="someone")
        refused = as_user(other_admin).post("/api/instances/admins/", {"email": someone.email}, format="json")
        assert refused.status_code == 403 and refused.json()["error"] == super_admin.ADD_REFUSED
        allowed = as_user(company.owner).post("/api/instances/admins/", {"email": someone.email}, format="json")
        assert allowed.status_code == 201

    def test_the_super_admin_is_never_removed(self, company, other_admin):
        row = InstanceAdmin.objects.get(user__email=PROVIDER)
        refused = as_user(other_admin).delete(f"/api/instances/admins/{row.pk}/")
        assert refused.status_code == 403 and refused.json()["error"] == super_admin.REMOVAL_REFUSED
        assert InstanceAdmin.objects.filter(pk=row.pk).exists()

    def test_another_instance_admin_can_be_removed(self, company, other_admin):
        row = InstanceAdmin.objects.get(user=other_admin)
        assert as_user(company.owner).delete(f"/api/instances/admins/{row.pk}/").status_code == 204
        assert not InstanceAdmin.objects.filter(pk=row.pk).exists()
