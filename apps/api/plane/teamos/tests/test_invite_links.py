# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""The link in an invitation email is a token and nothing else, kept only as its hash, and it is how someone new
sets up their account, without a code (invite_links.py, ADR 0022)."""

import datetime
import logging
import hashlib
import re
from unittest.mock import patch

import pytest
from django.core.cache import cache
from django.utils import timezone
from django.test import RequestFactory
from rest_framework.test import APIClient

from plane.bgtasks.workspace_invitation_task import workspace_invitation
from plane.db.models import User, Workspace, WorkspaceMember, WorkspaceMemberInvite
from plane.license.models import Instance, InstanceConfiguration
from plane.authentication.adapter.error import AuthenticationException
from plane.teamos import invitations, invite_links, signup
from plane.teamos.invitations import RESENT
from plane.teamos.models import Audit, InvitationLink, InvitationName

NEW = "new@teamos.invalid"
PASSWORD = "Harbour-Lights-42!"
MAIL_INVITATION = "plane.bgtasks.workspace_invitation_task.workspace_invitation.delay"


@pytest.fixture(autouse=True)
def fresh_cache():
    """Plane counts sign-in requests per address in the cache; each test starts without them."""
    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def instance(db):
    """An installation set up as TeamOS starts it: sign-up by invitation only, codes and passwords on."""
    made = Instance.objects.create(
        instance_name="",
        instance_id="teamos-test",
        current_version="0",
        last_checked_at=timezone.now(),
        is_setup_done=True,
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
def admin(db):
    return User.objects.create(email="admin@teamos.invalid", username="admin", first_name="Ada", display_name="ada")


@pytest.fixture
def company(admin):
    made = Workspace.objects.create(name="Harbour Claims", slug="harbour", owner=admin)
    WorkspaceMember.objects.create(workspace=made, member=admin, role=20)
    return made


def invite(workspace, email=NEW, role=15, by=None):
    made = WorkspaceMemberInvite.objects.create(
        workspace=workspace, email=email, role=role, token=f"plane-token-{email}"
    )
    if by is not None:  # Plane's models take created_by from the request, which a test has not
        WorkspaceMemberInvite.objects.filter(pk=made.pk).update(created_by=by)
        made.refresh_from_db()
    return made


def token_of(invitation):
    return invite_links.new_path(invitation).removeprefix(invite_links.PATH)


def browser():
    """A client as a browser is: Plane records its User-Agent at sign-in, and requires one."""
    return APIClient(HTTP_USER_AGENT="Mozilla/5.0 (pytest)")


def api(action=""):
    """The API behind the link's page: the token goes in the JSON body, never in the address."""
    return f"/api/teamos/invite/{action}"


def signed_in(email):
    user = User.objects.filter(email=email).first() or User.objects.create(email=email, username=email.split("@")[0])
    client = APIClient()
    client.force_authenticate(user=user)
    return client


@pytest.mark.django_db
class TestTheEmail:
    def mail(self, invitation, admin):
        with (
            patch("plane.bgtasks.workspace_invitation_task.get_connection"),
            patch("plane.bgtasks.workspace_invitation_task.EmailMultiAlternatives") as message,
        ):
            workspace_invitation(
                invitation.email, invitation.workspace_id, invitation.token, "https://teamos.test", admin.email
            )
        return message.call_args.kwargs["body"]

    def test_the_link_is_a_token_and_nothing_else(self, company, admin):
        invitation = invite(company, by=admin)
        body = self.mail(invitation, admin)
        links = re.findall(r"https://teamos\.test/invite/([A-Za-z0-9_-]+)", body)
        assert len(set(links)) == 1
        token = links[0]
        assert len(token) >= 43
        assert str(invitation.id) not in body and invitation.token not in body and "slug=" not in body
        row = InvitationLink.objects.get(invitation=invitation)
        assert row.token_hash == hashlib.sha256(token.encode()).hexdigest()

    def test_the_token_is_kept_nowhere_but_in_the_email(self, company, admin):
        invitation = invite(company, by=admin)
        token = re.search(r"/invite/([A-Za-z0-9_-]+)", self.mail(invitation, admin)).group(1)
        invitation.refresh_from_db()
        assert not invitation.message
        assert not InvitationLink.objects.filter(token_hash=token).exists()

    def test_mailing_it_again_replaces_the_link(self, company, admin):
        invitation = invite(company, by=admin)
        first = re.search(r"/invite/([A-Za-z0-9_-]+)", self.mail(invitation, admin)).group(1)
        second = re.search(r"/invite/([A-Za-z0-9_-]+)", self.mail(invitation, admin)).group(1)
        assert first != second
        assert InvitationLink.objects.filter(invitation=invitation).count() == 1
        assert APIClient().post(api(), {"token": first}, format="json").status_code == 404
        assert APIClient().post(api(), {"token": second}, format="json").status_code == 200


@pytest.mark.django_db
class TestThePage:
    def test_a_token_that_matches_nothing_says_only_that(self, instance, company):
        invite(company)
        answer = APIClient().post(api(), {"token": "not-a-real-token"}, format="json")
        assert answer.status_code == 404
        assert answer.json() == {"error": invite_links.NO_SUCH_LINK, "code": "invalid_link"}

    def test_someone_new_is_asked_to_set_up_their_account(self, instance, company, admin):
        token = token_of(invite(company, by=admin))
        answer = APIClient().post(api(), {"token": token}, format="json")
        assert answer.status_code == 200
        body = answer.json()
        assert (body["email"], body["access"], body["workspace"], body["invited_by"]) == (
            NEW,
            "Member",
            {"name": "Harbour Claims", "slug": "harbour"},
            "Ada",
        )
        assert (body["next"], body["signed_in_as"], body["passwords"]) == ("set_up", None, True)

    def test_the_token_is_in_no_address_and_no_log(self, instance, company, caplog):
        """Access logs and Plane's request log write every address: the token goes in the body (ADR 0022)."""
        token = token_of(invite(company))
        with caplog.at_level(logging.DEBUG):
            answer = APIClient().post(api(), {"token": token}, format="json")
        assert answer.status_code == 200
        assert any(record.name == "plane.api.request" for record in caplog.records)
        assert all(token not in record.getMessage() for record in caplog.records)
        assert APIClient().get(f"/api/teamos/invite/{token}/").status_code != 200  # the old address is gone

    def test_an_address_with_an_account_signs_in(self, instance, company):
        User.objects.create(email=NEW, username="new")
        assert APIClient().post(api(), {"token": token_of(invite(company))}, format="json").json()["next"] == "sign_in"

    def test_the_invited_person_signed_in_joins(self, instance, company):
        assert signed_in(NEW).post(api(), {"token": token_of(invite(company))}, format="json").json()["next"] == "join"

    def test_someone_else_signed_in_is_asked_to_switch(self, instance, company):
        body = signed_in("other@teamos.invalid").post(api(), {"token": token_of(invite(company))}, format="json").json()
        assert (body["next"], body["signed_in_as"]) == ("switch", "other@teamos.invalid")


@pytest.mark.django_db
class TestSettingUpAnAccount:
    """An invitation sent without a name (before names were asked, or by Plane's API): the page asks for it."""

    def test_someone_new_sets_up_their_account_and_joins_in_one_step(self, instance, company, admin):
        invitation = invite(company, role=15, by=admin)
        token = token_of(invitation)
        client = browser()
        answer = client.post(
            api("set-up/"),
            {"token": token, "first_name": " Nia ", "last_name": "Okafor", "password": PASSWORD},
            format="json",
        )
        assert answer.status_code == 200
        assert answer.json() == {"workspace": {"name": "Harbour Claims", "slug": "harbour"}, "redirect": "/harbour/"}
        user = User.objects.get(email=NEW)
        assert (user.first_name, user.last_name, user.is_password_autoset) == ("Nia", "Okafor", False)
        assert user.check_password(PASSWORD)
        assert WorkspaceMember.objects.get(workspace=company, member=user).role == 15
        assert user.profile.last_workspace_id == company.id
        # Signed in: Plane's own "me" answers.
        assert client.get("/api/users/me/").status_code == 200
        # The invitation is used up, and its link says so.
        assert not WorkspaceMemberInvite.objects.filter(pk=invitation.pk).exists()
        again = APIClient().post(api(), {"token": token}, format="json")
        assert (again.status_code, again.json()["code"]) == (410, "INVITATION_GONE")
        row = Audit.objects.get(action=invite_links.JOINED)
        assert (row.actor_user_id, row.summary) == (
            user.id,
            f"{NEW} joined the workspace as Member, from the invitation link",
        )

    def test_no_code_is_mailed(self, instance, company):
        with patch("plane.bgtasks.magic_link_code_task.magic_link.delay") as mail:
            browser().post(
                api("set-up/"),
                {"token": token_of(invite(company)), "first_name": "Nia", "password": PASSWORD},
                format="json",
            )
        mail.assert_not_called()
        assert User.objects.filter(email=NEW).exists()

    def test_a_weak_password_is_refused_with_the_reason(self, instance, company):
        answer = browser().post(
            api("set-up/"),
            {"token": token_of(invite(company)), "first_name": "Nia", "password": "password"},
            format="json",
        )
        assert answer.status_code == 400
        assert answer.json()["fields"] == {"password": invite_links.PASSWORD_WEAK}
        assert not User.objects.filter(email=NEW).exists()

    def test_a_first_name_and_a_password_are_needed(self, instance, company):
        token = token_of(invite(company))
        no_name = browser().post(api("set-up/"), {"token": token, "password": PASSWORD}, format="json")
        assert (no_name.status_code, no_name.json()["fields"]) == (400, {"first_name": invite_links.NAME_NEEDED})
        no_password = browser().post(api("set-up/"), {"token": token, "first_name": "Nia"}, format="json")
        assert (no_password.status_code, no_password.json()["fields"]) == (
            400,
            {"password": invite_links.PASSWORD_NEEDED},
        )
        assert not User.objects.filter(email=NEW).exists()

    def test_with_codes_only_the_account_has_no_password(self, instance, company):
        InstanceConfiguration.objects.filter(key="ENABLE_EMAIL_PASSWORD").update(value="0")
        answer = browser().post(
            api("set-up/"), {"token": token_of(invite(company)), "first_name": "Nia"}, format="json"
        )
        assert answer.status_code == 200
        assert User.objects.get(email=NEW).is_password_autoset

    def test_an_address_with_an_account_signs_in_instead(self, instance, company):
        User.objects.create(email=NEW, username="new")
        answer = browser().post(
            api("set-up/"),
            {"token": token_of(invite(company)), "first_name": "Nia", "password": PASSWORD},
            format="json",
        )
        assert answer.status_code == 409
        assert (
            answer.json()["error"]
            == f"{NEW} already has an account. Sign in with it, then open the link again to join."
        )

    def test_an_expired_invitation_sets_up_nothing(self, instance, company):
        invitation = invite(company)
        WorkspaceMemberInvite.objects.filter(pk=invitation.pk).update(
            created_at=timezone.now() - datetime.timedelta(days=8)
        )
        answer = browser().post(
            api("set-up/"), {"token": token_of(invitation), "first_name": "Nia", "password": PASSWORD}, format="json"
        )
        assert (answer.status_code, answer.json()["code"]) == (410, "INVITATION_EXPIRED")
        assert not User.objects.filter(email=NEW).exists()


@pytest.mark.django_db
class TestJoining:
    def test_the_invited_person_joins(self, instance, company):
        invitation = invite(company, role=5)
        answer = signed_in(NEW).post(api("join/"), {"token": token_of(invitation)}, format="json")
        assert answer.status_code == 200
        assert WorkspaceMember.objects.get(workspace=company, member__email=NEW).role == 5

    def test_someone_else_signed_in_is_refused_with_the_reason(self, instance, company):
        answer = signed_in("other@teamos.invalid").post(
            api("join/"), {"token": token_of(invite(company))}, format="json"
        )
        assert answer.status_code == 403
        assert answer.json()["error"] == (
            f"This invitation is for {NEW}, and you are signed in as other@teamos.invalid. Sign out, then open the "
            "link again and sign in as the invited address."
        )
        assert not WorkspaceMember.objects.filter(workspace=company, member__email="other@teamos.invalid").exists()

    def test_nobody_signed_in_is_asked_to_sign_in(self, instance, company):
        answer = browser().post(api("join/"), {"token": token_of(invite(company))}, format="json")
        assert answer.status_code == 401

    def test_a_link_works_once(self, instance, company):
        token = token_of(invite(company))
        client = signed_in(NEW)
        assert client.post(api("join/"), {"token": token}, format="json").status_code == 200
        assert client.post(api("join/"), {"token": token}, format="json").status_code == 410

    def test_resending_replaces_the_link(self, instance, company, admin):
        old = invite(company, by=admin)
        token = token_of(old)
        session = APIClient()
        session.force_authenticate(user=admin)
        with patch(MAIL_INVITATION):
            assert session.post(f"/api/teamos/workspaces/harbour/invitations/{old.id}/resend/").status_code == 200
        assert Audit.objects.filter(action=RESENT).exists()
        answer = signed_in(NEW).post(api("join/"), {"token": token}, format="json")
        assert (answer.status_code, answer.json()["code"]) == (410, "INVITATION_GONE")


@pytest.mark.django_db
class TestNoOtherWayIn:
    def test_plane_s_own_link_is_switched_off(self, instance, company):
        invitation = invite(company)
        url = f"/api/workspaces/harbour/invitations/{invitation.id}/join/"
        for answer in (APIClient().get(url), signed_in(NEW).post(url, {"token": invitation.token, "accepted": True})):
            assert answer.status_code == 410
            assert answer.json() == {"error": invite_links.OLD_LINK, "error_code": "OLD_INVITATION_LINK"}
        assert not WorkspaceMember.objects.filter(workspace=company, member__email=NEW).exists()

    def test_the_members_page_offers_no_copy_link(self, instance, company, admin):
        invite(company)
        session = APIClient()
        session.force_authenticate(user=admin)
        rows = session.get("/api/workspaces/harbour/invitations/").json()
        assert [row["invite_link"] for row in rows] == [None]

    def test_plane_s_password_sign_up_makes_no_account_for_an_invited_address(self, instance, company):
        invite(company)
        answer = APIClient().post("/auth/sign-up/", {"email": NEW, "password": PASSWORD})
        assert answer.status_code == 302
        assert "SIGNUP_DISABLED" in answer["Location"]
        assert not User.objects.filter(email=NEW).exists()

    def test_no_way_of_signing_up_makes_an_account_without_the_link(self, instance, company):
        # Plane's sign-up check, which every way of signing up goes through (a password, a code, an identity
        # provider), asks refuse_new_account() first.
        invitation = invite(company)
        request = RequestFactory().post("/auth/magic-sign-up/")
        with pytest.raises(AuthenticationException) as refused:
            signup.refuse_new_account(request, NEW)
        assert refused.value.error_message == "SIGNUP_DISABLED"
        setattr(request, invite_links.REQUEST_ATTRIBUTE, invitation)
        signup.refuse_new_account(request, NEW)  # set up from the link: let through
        with pytest.raises(AuthenticationException):
            signup.refuse_new_account(request, "other@teamos.invalid")  # the link is for one address


def named(invitation, first="Nia", last="Okafor"):
    InvitationName.objects.create(
        workspace_id=invitation.workspace_id, invitation=invitation, first_name=first, last_name=last
    )
    return invitation


@pytest.mark.django_db
class TestTheNameIsTheInvitation_s:
    """The admin types the name when inviting; the invited person is not asked for it."""

    def test_the_page_shows_the_name(self, instance, company):
        body = APIClient().post(api(), {"token": token_of(named(invite(company)))}, format="json").json()
        assert body["name"] == {"first_name": "Nia", "last_name": "Okafor"}
        assert (
            APIClient()
            .post(api(), {"token": token_of(invite(company, email="other@teamos.invalid"))}, format="json")
            .json()["name"]
            is None
        )

    def test_the_account_takes_the_name_and_none_is_asked(self, instance, company):
        token = token_of(named(invite(company)))
        answer = browser().post(
            api("set-up/"), {"token": token, "password": PASSWORD, "first_name": "Someone"}, format="json"
        )
        assert answer.status_code == 200
        user = User.objects.get(email=NEW)
        assert (user.first_name, user.last_name) == ("Nia", "Okafor")

    def test_plane_s_invite_form_needs_a_first_name(self, instance, company, admin):
        session = APIClient()
        session.force_authenticate(user=admin)
        with patch(MAIL_INVITATION) as mail:
            answer = session.post(
                "/api/workspaces/harbour/invitations/",
                {
                    "emails": [
                        {"email": "nia@teamos.invalid", "role": 15, "first_name": "Nia"},
                        {"email": "omar@teamos.invalid", "role": 15, "first_name": "  "},
                    ]
                },
                format="json",
            )
        assert answer.status_code == 400
        assert answer.json() == {
            "error": "Type the first name of each person you invite: omar@teamos.invalid.",
            "code": "NAME_NEEDED",
        }
        mail.assert_not_called()
        assert not WorkspaceMemberInvite.objects.filter(workspace=company).exists()

    def test_a_form_without_names_is_told_where_names_are_asked(self, instance, company, admin):
        session = APIClient()
        session.force_authenticate(user=admin)
        answer = session.post(
            "/api/workspaces/harbour/invitations/", {"emails": [{"email": NEW, "role": 15}]}, format="json"
        )
        assert (answer.status_code, answer.json()["error"]) == (400, invitations.NAMES_ELSEWHERE)

    def test_plane_s_invite_form_keeps_each_name(self, instance, company, admin):
        session = APIClient()
        session.force_authenticate(user=admin)
        with patch(MAIL_INVITATION):
            answer = session.post(
                "/api/workspaces/harbour/invitations/",
                {
                    "emails": [
                        {"email": "Nia@teamos.invalid", "role": 15, "first_name": " Nia ", "last_name": "Okafor"},
                        {"email": "omar@teamos.invalid", "role": 5, "first_name": "Omar"},
                    ]
                },
                format="json",
            )
        assert answer.status_code == 200
        names = {
            row.invitation.email: (row.first_name, row.last_name)
            for row in InvitationName.objects.select_related("invitation")
        }
        assert names == {"nia@teamos.invalid": ("Nia", "Okafor"), "omar@teamos.invalid": ("Omar", "")}

    def test_resending_keeps_the_name(self, instance, company, admin):
        old = named(invite(company, by=admin))
        session = APIClient()
        session.force_authenticate(user=admin)
        with patch(MAIL_INVITATION):
            assert session.post(f"/api/teamos/workspaces/harbour/invitations/{old.id}/resend/").status_code == 200
        new = WorkspaceMemberInvite.objects.get(workspace=company, email=NEW)
        assert invitations.name_of(new) == ("Nia", "Okafor")

    def test_an_invitation_from_the_org_chart_takes_the_person_s_name(self, instance, company, admin):
        request = RequestFactory().post("/", HTTP_HOST="teamos.test")
        request.user = admin
        with patch(MAIL_INVITATION):
            new = invitations.send_new(company, request, NEW, 15, full_name="Nia  van der Berg")
        assert invitations.name_of(new) == ("Nia", "van der Berg")
