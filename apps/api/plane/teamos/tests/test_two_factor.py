# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Two-factor sign-in (plane/teamos/two_factor.py), through every way in."""

import base64
import time
from datetime import timedelta
from io import StringIO

import pytest
from django.core.cache import cache
from django.core.management import CommandError, call_command
from django.test import Client
from django.utils import timezone

from plane.db.models import User, Workspace, WorkspaceMember
from plane.license.models import Instance, InstanceAdmin
from plane.teamos import invite_links, two_factor
from plane.teamos.models import RememberedBrowser, TwoFactor
from plane.teamos.plane import WorkspaceMemberInvite, encrypt_data

from .test_mail import configure

PASSWORD = "Harbour-9-lights!"
STEP = "/api/teamos/second-step/"
GOD_STEP = "/api/teamos/instances/second-step/"
MINE = "/api/teamos/two-factor/"
GOD = "/api/teamos/instances/two-factor/"
SECRET = base64.b32encode(b"12345678901234567890").decode()


def browser():
    return Client(HTTP_USER_AGENT="tests")


@pytest.fixture(autouse=True)
def installation(db, settings, monkeypatch):
    monkeypatch.delenv("TEAMOS_ADMIN_EMAIL", raising=False)
    settings.WEB_URL = settings.APP_BASE_URL = settings.ADMIN_BASE_URL = "http://testserver"
    cache.clear()
    Instance.objects.create(
        instance_name="",
        instance_id="teamos-test",
        current_version="0",
        last_checked_at=timezone.now(),
        is_setup_done=True,
    )
    configure(TEAMOS_REQUIRE_TWO_FACTOR="1", ENABLE_SIGNUP="0", EMAIL_HOST="mail.invalid", ENABLE_EMAIL_PASSWORD="1")
    yield
    cache.clear()


def person(name, admin=False):
    made = User.objects.create(email=f"{name}@harbour.test", username=name)
    made.set_password(PASSWORD)
    made.save()
    if admin:
        InstanceAdmin.objects.create(instance=Instance.objects.first(), user=made, role=20)
    return made


@pytest.fixture
def ada():
    made = person("ada")
    workspace = Workspace.objects.create(name="Harbour", slug="harbour", owner=made)
    WorkspaceMember.objects.create(workspace=workspace, member=made, role=20)
    return made


def with_app(user, recovery=()):
    return TwoFactor.objects.create(
        user=user,
        secret=encrypt_data(SECRET),
        recovery_hashes=[two_factor.recovery_hash(user, code) for code in recovery],
    )


def now_code(secret=SECRET, ahead=0):
    return two_factor.code_at(secret, int(time.time()) // 30 + ahead)


def wrong_code():
    right = {now_code(ahead=n) for n in range(-3, 4)}
    return next(code for code in (f"{n:06d}" for n in range(20)) if code not in right)


def post(client, url, **body):
    return client.post(url, body, content_type="application/json")


def signed_in(client):
    return client.session.get("_auth_user_id")


def by_password(client, user, url="/auth/sign-in/", **more):
    return client.post(url, {"email": user.email, "password": PASSWORD, **more})


class TestCodes:
    # RFC 6238, appendix B (SHA-1), its last six digits.
    @pytest.mark.parametrize("at,code", [(59, "287082"), (1111111109, "081804"), (20000000000, "353130")])
    def test_the_standard_s_own_examples(self, at, code):
        assert two_factor.code_at(SECRET, at // 30) == code

    def test_the_qr_code_holds_the_key(self, ada):
        given = two_factor.for_the_app(ada, SECRET)
        assert given["secret"] == SECRET and given["qr"]["size"] > 20 and given["qr"]["path"].startswith("M")


class TestEveryWayIn:
    """Nobody gets a session before the code, whichever way they came."""

    def held(self, client, response, to="http://testserver/accounts/second-step/"):
        assert response.status_code == 302 and response["Location"] == to
        assert not signed_in(client)
        assert client.get("/api/users/me/").status_code == 401

    def test_password(self, ada):
        with_app(ada)
        client = browser()
        self.held(client, by_password(client, ada, next_path="/harbour/teamos/"))
        assert client.get(STEP).json() == {"email": ada.email, "next": "code", "remember_days": 30}
        answer = post(client, STEP, code=now_code())
        assert answer.status_code == 200 and "harbour/teamos" in answer.json()["redirect"]
        assert answer.json()["recovery_codes"] is None
        assert signed_in(client) == str(ada.pk) and client.get("/api/users/me/").status_code == 200
        assert two_factor.PENDING not in client.session

    @pytest.mark.parametrize("url", ["/auth/magic-sign-in/", "/auth/spaces/magic-sign-in/", "/auth/spaces/sign-in/"])
    def test_emailed_code_and_public_boards(self, ada, url, monkeypatch):
        with_app(ada)
        from plane.authentication.provider.credentials.magic_code import MagicCodeProvider

        monkeypatch.setattr(MagicCodeProvider, "authenticate", lambda self: ada)
        client = browser()
        self.held(client, client.post(url, {"email": ada.email, "password": PASSWORD, "code": "123456"}))
        assert post(client, STEP, code=now_code()).status_code == 200
        assert signed_in(client) == str(ada.pk)

    def test_a_sign_in_provider(self, ada, monkeypatch):
        with_app(ada)
        from plane.authentication.views.app import google

        class Provider:
            def __init__(self, **kwargs):
                pass

            def authenticate(self):
                return ada

        monkeypatch.setattr(google, "GoogleOAuthProvider", Provider)
        client = browser()
        session = client.session
        session["state"] = "s"
        session.save()
        self.held(client, client.get("/auth/google/callback/", {"code": "c", "state": "s"}))

    def test_the_invitation_link(self, ada):
        workspace = Workspace.objects.get(slug="harbour")
        invitation = WorkspaceMemberInvite.objects.create(
            workspace=workspace, email="nina@harbour.test", token="t", role=15
        )
        token = invite_links.new_path(invitation).strip("/").split("/")[-1]
        client = browser()
        answer = post(client, "/api/teamos/invite/set-up/", token=token, first_name="Nina", password=PASSWORD)
        assert answer.status_code == 200, answer.content
        assert answer.json()["redirect"] == "http://testserver/accounts/second-step/"
        assert not signed_in(client)
        nina = User.objects.get(email="nina@harbour.test")
        assert WorkspaceMember.objects.filter(member=nina, workspace=workspace, is_active=True).exists()
        secret = client.get(STEP).json()["app"]["secret"]
        done = post(client, STEP, code=now_code(secret))
        assert done.json()["redirect"] == "/harbour/" and signed_in(client) == str(nina.pk)

    def test_god_mode(self):
        head = person("head", admin=True)
        with_app(head)
        client = browser()
        response = by_password(client, head, "/api/instances/admins/sign-in/")
        assert response["Location"] == "http://testserver/god-mode/second-step/"
        assert client.get("/api/instances/admins/me/").status_code in (401, 403)
        # God mode's session is its own: the web app's address knows nothing of this sign-in.
        assert client.get(STEP).status_code == 401
        answer = post(client, GOD_STEP, code=now_code())
        assert answer.json()["redirect"].endswith("/god-mode/general/")
        assert client.get("/api/instances/admins/me/").status_code == 200

    def test_a_new_password_keeps_the_session(self, ada):
        with_app(ada)
        client = browser()
        client.force_login(ada)
        answer = post(client, "/auth/change-password/", old_password=PASSWORD, new_password="Another-7-lights!")
        assert answer.status_code == 200, answer.content
        assert client.get("/api/users/me/").status_code == 200

    def test_someone_else_s_session_ends_while_a_sign_in_waits(self, ada):
        omar = person("omar")
        with_app(ada)
        client = browser()
        client.force_login(omar)
        by_password(client, ada)
        assert not signed_in(client)


class TestWhoIsAsked:
    def test_nobody_while_it_is_not_required_and_not_set_up(self, ada):
        configure(TEAMOS_REQUIRE_TWO_FACTOR="0")
        client = browser()
        by_password(client, ada)
        assert signed_in(client) == str(ada.pk)

    def test_whoever_set_it_up_even_so(self, ada):
        configure(TEAMOS_REQUIRE_TWO_FACTOR="0")
        with_app(ada)
        client = browser()
        by_password(client, ada)
        assert not signed_in(client)

    def test_a_wrong_password_never_gets_to_the_code(self, ada):
        with_app(ada)
        client = browser()
        client.post("/auth/sign-in/", {"email": ada.email, "password": "wrong"})
        assert client.get(STEP).status_code == 401


class TestSettingUpAtSignIn:
    def test_the_first_code_keeps_the_app_and_shows_the_recovery_codes_once(self, ada):
        client = browser()
        by_password(client, ada)
        first = client.get(STEP)
        assert first["Cache-Control"] == "no-store"
        secret = first.json()["app"]["secret"]
        assert client.get(STEP).json()["app"]["secret"] == secret
        assert secret not in str(dict(client.session))
        assert post(client, STEP, code=wrong_code()).status_code == 400
        assert not TwoFactor.objects.exists() and not signed_in(client)
        done = post(client, STEP, code=now_code(secret)).json()
        assert len(set(done["recovery_codes"])) == 10 and signed_in(client) == str(ada.pk)
        kept = TwoFactor.objects.get(user=ada)
        assert secret not in kept.secret and done["recovery_codes"][0] not in str(kept.recovery_hashes)

    def test_a_second_browser_cannot_set_up_another_app(self, ada):
        one, two = browser(), browser()
        by_password(one, ada)
        by_password(two, ada)
        secrets = [client.get(STEP).json()["app"]["secret"] for client in (one, two)]
        assert post(one, STEP, code=now_code(secrets[0])).status_code == 200
        assert post(two, STEP, code=now_code(secrets[1])).status_code == 401
        assert not signed_in(two)


class TestTheCode:
    @pytest.fixture
    def client(self, ada):
        with_app(ada, recovery=["abcd-efgh-ijkl-mnop"])
        client = browser()
        by_password(client, ada)
        return client

    @pytest.mark.parametrize("code", ["", None, 5, [], {"a": 1}, "abc"])
    def test_what_is_not_a_code(self, client, code):
        assert post(client, STEP, code=code).status_code == 400
        assert not signed_in(client)

    def test_typed_with_a_space(self, client):
        code = now_code()
        assert post(client, STEP, code=f"{code[:3]} {code[3:]}").status_code == 200

    def test_works_once(self, client, ada):
        code = now_code()
        assert post(client, STEP, code=code).status_code == 200
        again = browser()
        by_password(again, ada)
        assert post(again, STEP, code=code).status_code == 400

    def test_a_recovery_code_works_once(self, client, ada):
        assert post(client, STEP, code="ABCD EFGH IJKL MNOP").status_code == 200
        again = browser()
        by_password(again, ada)
        assert post(again, STEP, code="abcd-efgh-ijkl-mnop").status_code == 400

    def test_five_wrong_codes_lock_it(self, client, ada):
        for _ in range(5):
            assert post(client, STEP, code=wrong_code()).status_code == 400
        locked = post(client, STEP, code=now_code())
        assert locked.status_code == 429 and "15 minutes" in locked.json()["error"]
        assert not signed_in(client)
        TwoFactor.objects.update(locked_until=timezone.now() - timedelta(seconds=1))
        assert post(client, STEP, code=now_code()).status_code == 200

    def test_a_secret_that_cannot_be_read_lets_nobody_in(self, client, ada):
        TwoFactor.objects.update(secret="not-encrypted")
        assert post(client, STEP, code=two_factor.code_at("", int(time.time()) // 30)).status_code == 400

    @pytest.mark.parametrize("change", ["password", "reset", "deleted", "old"])
    def test_a_waiting_sign_in_is_cancelled(self, client, ada, change, monkeypatch):
        if change == "password":
            ada.set_password("Another-7-lights!")
            ada.save()
        elif change == "reset":
            two_factor.forget(ada)
        elif change == "deleted":
            User.objects.filter(pk=ada.pk).update(is_bot=True)
        else:
            monkeypatch.setattr(two_factor, "PENDING_SECONDS", -1)
        assert client.get(STEP).status_code == 401
        assert post(client, STEP, code=now_code()).status_code == 401


class TestRememberedBrowsers:
    def test_is_not_asked_again_until_it_is_forgotten(self, ada):
        with_app(ada)
        client = browser()
        by_password(client, ada)
        answer = post(client, STEP, code=now_code(), remember=True)
        cookie = answer.cookies[two_factor.cookie_of(ada)]
        assert cookie["httponly"] and cookie["samesite"] == "Lax"
        assert cookie.value not in RememberedBrowser.objects.get().token_hash
        client.post("/auth/sign-out/")
        by_password(client, ada)
        assert signed_in(client) == str(ada.pk)
        client.post("/auth/sign-out/")
        two_factor.forget_browsers(ada)
        by_password(client, ada)
        assert not signed_in(client)

    def test_not_past_its_days_nor_for_someone_else(self, ada):
        omar = person("omar")
        with_app(ada)
        with_app(omar)
        client = browser()
        by_password(client, ada)
        token = post(client, STEP, code=now_code(), remember=True).cookies[two_factor.cookie_of(ada)].value
        other = browser()
        other.cookies[two_factor.cookie_of(omar)] = token
        by_password(other, omar)
        assert not signed_in(other)
        RememberedBrowser.objects.update(expires_at=timezone.now())
        client.post("/auth/sign-out/")
        by_password(client, ada)
        assert not signed_in(client)


class TestMySettings:
    @pytest.fixture
    def client(self, ada):
        configure(TEAMOS_REQUIRE_TWO_FACTOR="0")
        client = browser()
        client.force_login(ada)
        return client

    def test_only_signed_in(self):
        assert browser().get(MINE).status_code == 401

    def test_on_new_codes_and_off(self, client, ada):
        assert client.get(MINE).json() == {"on": False, "required": False, "recovery_codes_left": 0, "browsers": 0}
        secret = post(client, MINE, action="start").json()["app"]["secret"]
        on = post(client, MINE, action="confirm", code=now_code(secret)).json()
        assert on["on"] and len(on["recovery_codes"]) == 10
        fresh = post(client, MINE, action="recovery_codes", code=on["recovery_codes"][0]).json()
        assert not set(fresh["recovery_codes"]) & set(on["recovery_codes"])
        assert post(client, MINE, action="turn_off", code=on["recovery_codes"][1]).status_code == 400
        assert post(client, MINE, action="turn_off", code=fresh["recovery_codes"][0]).json()["on"] is False

    def test_another_app_needs_the_one_they_have(self, client, ada):
        with_app(ada)
        secret = post(client, MINE, action="start").json()["app"]["secret"]
        assert post(client, MINE, action="confirm", code=now_code(secret)).status_code == 400
        assert post(client, MINE, action="confirm", code=wrong_code(), current=now_code()).status_code == 400
        changed = post(client, MINE, action="confirm", code=now_code(secret), current=now_code())
        assert changed.status_code == 200
        assert two_factor.decrypt_data(TwoFactor.objects.get(user=ada).secret) == secret

    def test_not_off_while_it_is_required(self, client, ada):
        with_app(ada)
        configure(TEAMOS_REQUIRE_TWO_FACTOR="1")
        assert post(client, MINE, action="turn_off", code=now_code()).status_code == 403
        assert two_factor.of(ada)

    @pytest.mark.parametrize("action,status", [("turn_off", 409), ("recovery_codes", 409), ("else", 400), (None, 400)])
    def test_what_there_is_nothing_to_do_for(self, client, action, status):
        assert post(client, MINE, action=action).status_code == status


class TestGodMode:
    def god(self, user):
        """Signed in to God mode, through the second step."""
        with_app(user)
        client = browser()
        by_password(client, user, "/api/instances/admins/sign-in/")
        assert post(client, GOD_STEP, code=now_code()).status_code == 200
        return client

    def test_the_switch(self):
        client = self.god(person("head", admin=True))
        assert post(client, GOD, required=False).json()["required"] is False
        assert two_factor.required() is False
        assert post(client, GOD, required=True).json()["required"] is True
        assert post(client, GOD, required="yes").status_code == 400

    def test_only_an_instance_admin(self, ada):
        client = browser()
        assert client.get(GOD).status_code == 401
        by_password(client, ada, "/api/instances/admins/sign-in/")
        assert client.get(GOD).status_code == 401
        assert post(client, GOD, required=False).status_code in (401, 403)

    def test_resets(self, ada, monkeypatch):
        head, other = person("head", admin=True), person("other", admin=True)
        with_app(ada)
        with_app(other)
        client = self.god(head)
        people = {p["email"]: p for p in client.get(GOD).json()["people"]}
        assert (people[ada.email]["on"], people[ada.email]["can_reset"]) == (True, True)
        assert not people[head.email]["can_reset"] and not people[other.email]["can_reset"]
        assert post(client, GOD, reset=str(ada.pk)).status_code == 200
        assert two_factor.of(ada) is None
        assert post(client, GOD, reset=str(head.pk)).status_code == 403
        assert post(client, GOD, reset=str(other.pk)).status_code == 403
        assert post(client, GOD, reset="nobody").status_code == 404
        monkeypatch.setenv("TEAMOS_ADMIN_EMAIL", head.email)
        assert post(client, GOD, reset=str(other.pk)).status_code == 200


class TestTheCommand:
    def test_removes_it(self, ada):
        with_app(ada)
        out = StringIO()
        call_command("teamos_reset_two_factor", ada.email.upper(), stdout=out)
        assert ada.email in out.getvalue() and two_factor.of(ada) is None

    def test_says_what_is_wrong(self, ada):
        with pytest.raises(CommandError, match="no account"):
            call_command("teamos_reset_two_factor", "nobody@harbour.test")
        with pytest.raises(CommandError, match="nothing changed"):
            call_command("teamos_reset_two_factor", ada.email)
