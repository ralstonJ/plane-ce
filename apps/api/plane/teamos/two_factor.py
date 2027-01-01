# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""The second step of sign-in: a 6-digit code from an authenticator app (TOTP, RFC 6238), after the password, the
emailed code, the invitation link or the sign-in provider, in the web app, on public boards and in God mode
(ADR 0028).

Who is asked. Whoever has set up an authenticator app, and, while God mode › Two-factor sign-in requires it
(TEAMOS_REQUIRE_TWO_FACTOR), everyone: a person without an app sets one up before they get in. Not asked: a
browser the person asked to be remembered in (30 days).

How no way in is missed. Plane makes every session in one function, user_login(). hold(), a marked line at its
start, makes no session for someone who still has to give a code: it notes in the browser's session who is
waiting, and user_login() returns. SecondStep, a middleware, then sends the browser to the page that asks for the
code instead of where the view was sending it. Should any of that fail, the person is simply not signed in.

What waits. PENDING in the session: the account, where the sign-in goes on to, and a fingerprint of the account's
password and app, so that a new password or a reset cancels every sign-in that was waiting. It lasts 10 minutes.

Guessing. Five wrong codes lock the step for 15 minutes, counted in the database. A code works once.

Getting back in. Ten recovery codes, each good once, shown when the app is set up and kept only as hashes; a reset
by an instance admin in God mode (of another instance admin: by the super admin alone); and, for whoever runs the
server, `manage.py teamos_reset_two_factor <email>`.
"""

import base64
import hashlib
import hmac
import logging
import os
import secrets
import struct
import time
from datetime import timedelta
from urllib.parse import quote, urlencode

import segno
from django.conf import settings
from django.db import transaction
from django.http import HttpResponseRedirect
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac

from .errors import TeamosError
from .models import RememberedBrowser, TwoFactor
from .plane import (
    User,
    auth_base_host,
    decrypt_data,
    encrypt_data,
    get_configuration_value,
    user_login,
)

logger = logging.getLogger("plane.authentication")

REQUIRED = "TEAMOS_REQUIRE_TWO_FACTOR"
ISSUER = "TeamOS"

STEP_SECONDS = 30
# How many steps a phone's clock may be off, each way.
DRIFT = 1
MAX_FAILURES = 5
LOCK = timedelta(minutes=15)
PENDING_SECONDS = 10 * 60
REMEMBERED = timedelta(days=30)
RECOVERY_CODES = 10

PENDING = "teamos_second_step"
NEW_SECRET = "teamos_new_authenticator"
# Set on the request once the second step is done, so that hold() lets it through.
DONE = "teamos_second_step_done"
HELD = "teamos_second_step_held"

APP, SPACE, ADMIN = "app", "space", "admin"

WRONG = "That code isn't right. Type the code your authenticator app shows now."
SIGN_IN_AGAIN = "This sign-in has expired. Sign in again."

# God mode's switch, loaded from the environment the first time Plane starts with it (configure_instance).
two_factor_config_variables = [
    {
        "key": REQUIRED,
        "value": os.environ.get(REQUIRED, "0"),
        "category": "AUTHENTICATION",
        "is_encrypted": False,
    },
]


# ---- Codes --------------------------------------------------------------------------------------
def code_at(secret, step):
    """The 6 digits an authenticator app shows for this secret in this 30-second step."""
    digest = hmac.new(base64.b32decode(secret), struct.pack(">Q", step), hashlib.sha1).digest()
    offset = digest[-1] & 15
    return f"{(struct.unpack('>I', digest[offset : offset + 4])[0] & 0x7FFFFFFF) % 1_000_000:06d}"


def step_of(secret, code, after=0):
    """The step this code is of, among those the clock allows and after the last one used; or None."""
    now = int(time.time()) // STEP_SECONDS
    for step in range(now - DRIFT, now + DRIFT + 1):
        if step > after and constant_time_compare(code_at(secret, step), code):
            return step
    return None


def cleaned(code):
    """A code as typed, without its spaces and dashes."""
    return "".join(c for c in code if c.isalnum()).lower() if isinstance(code, str) else ""


def recovery_hash(user, code):
    return salted_hmac(f"teamos-recovery:{user.pk}", cleaned(code), algorithm="sha256").hexdigest()


def new_recovery_codes(user):
    """(the codes to show once, their hashes to keep)."""
    codes = [base64.b32encode(secrets.token_bytes(10)).decode().lower() for _ in range(RECOVERY_CODES)]
    return ["-".join(c[i : i + 4] for i in range(0, 16, 4)) for c in codes], [recovery_hash(user, c) for c in codes]


def new_secret():
    return base64.b32encode(secrets.token_bytes(20)).decode()


def for_the_app(user, secret):
    """What a person needs to add the account to their app: the key, and its QR code as an SVG path."""
    label = quote(f"{ISSUER}:{user.email}")
    uri = f"otpauth://totp/{label}?{urlencode({'secret': secret, 'issuer': ISSUER})}"
    rows = [bytes(row) for row in segno.make(uri, error="m", micro=False).matrix_iter(border=4)]
    path = "".join(f"M{x} {y}h1v1h-1z" for y, row in enumerate(rows) for x, dark in enumerate(row) if dark)
    return {"secret": secret, "qr": {"size": len(rows), "path": path}}


# ---- Who is asked -------------------------------------------------------------------------------
def required():
    """God mode requires a second step of everyone."""
    (value,) = get_configuration_value([{"key": REQUIRED, "default": os.environ.get(REQUIRED, "0")}])
    return value == "1"


def of(user):
    return TwoFactor.objects.filter(user=user).first()


def _plain(request):
    """Django's request, under the one Django REST framework wraps it in."""
    return getattr(request, "_request", request)


def done(request):
    """This request's sign-in needs no code from us: it was given."""
    setattr(_plain(request), DONE, True)


def held(request):
    return getattr(_plain(request), HELD, False)


def cookie_of(user):
    return f"teamos-remembered-{user.pk.hex[:12]}"


def _token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def is_remembered(request, user):
    token = request.COOKIES.get(cookie_of(user))
    return (
        bool(token)
        and RememberedBrowser.objects.filter(
            user=user, token_hash=_token_hash(token), expires_at__gt=timezone.now()
        ).exists()
    )


def fingerprint(user, app):
    return salted_hmac("teamos-second-step", f"{user.password}|{app.pk if app else ''}", algorithm="sha256").hexdigest()


def hold(request, user, is_app=False, is_admin=False, is_space=False):
    """Whether this sign-in must wait for a code. If so, notes who is waiting; the caller then makes no session."""
    plain = _plain(request)
    if user.is_bot or getattr(plain, DONE, False):
        return False
    # Already signed in as this person in this browser: a new password renews the session they have.
    if request.user.is_authenticated and request.user.pk == user.pk:
        return False
    app = of(user)
    if app is None and not required():
        return False
    if app is not None and is_remembered(plain, user):
        return False
    # Nobody stays signed in while someone else waits, and the session's key is a new one, as at any sign-in.
    if request.user.is_authenticated:
        request.session.flush()
    else:
        request.session.cycle_key()
    request.session[PENDING] = {
        "user": str(user.pk),
        "state": fingerprint(user, app),
        "at": int(time.time()),
        "to": ADMIN if is_admin else SPACE if is_space else APP,
        "next": None,
    }
    setattr(plain, HELD, True)
    return True


def page(request, next_url):
    """The address of the page that asks for the code; the sign-in goes on to next_url after it."""
    pending = {**request.session[PENDING], "next": next_url}
    request.session[PENDING] = pending
    if pending["to"] == ADMIN:
        return f"{auth_base_host(request=request, is_admin=True).rstrip('/')}/second-step/"
    # A public board's sign-in too: Plane's own image serves the boards, and it has no such page.
    return f"{auth_base_host(request=request, is_app=True).rstrip('/')}/accounts/second-step/"


class SecondStep:
    """Sends a browser whose sign-in was held to the page that asks for the code, instead of into the app."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if held(request) and response.status_code in (301, 302, 303):
            return HttpResponseRedirect(page(request, response["Location"]))
        return response


# ---- The waiting sign-in ------------------------------------------------------------------------
class Waiting:
    """The sign-in that waits in this browser's session."""

    def __init__(self, request):
        pending = request.session.get(PENDING)
        user = None
        if isinstance(pending, dict) and time.time() - pending["at"] < PENDING_SECONDS:
            user = User.objects.filter(pk=pending["user"], is_bot=False).first()
        app = of(user) if user else None
        if user is None or not constant_time_compare(pending["state"], fingerprint(user, app)):
            request.session.pop(PENDING, None)
            request.session.pop(NEW_SECRET, None)
            raise TeamosError(SIGN_IN_AGAIN, code="sign_in_again", status=401)
        self.request, self.pending, self.user, self.app = request, pending, user, app

    def details(self):
        out = {"email": self.user.email, "next": "code" if self.app else "set_up", "remember_days": REMEMBERED.days}
        if self.app is None:
            out["app"] = for_the_app(self.user, secret_being_set_up(self.request))
        return out

    def finish(self, code, remember):
        """Check the code, sign the person in, and say where to go on to (and the recovery codes, once)."""
        codes = None
        if self.app is None:
            codes = set_up(self.request, self.user, code)
        else:
            check(self.user, code)
        token = remember_browser(self.request, self.user) if remember is True else None
        pending = self.pending
        self.request.session.pop(PENDING, None)
        done(self.request)
        user_login(
            request=self.request,
            user=self.user,
            is_app=pending["to"] == APP,
            is_admin=pending["to"] == ADMIN,
            is_space=pending["to"] == SPACE,
        )
        return {"redirect": pending["next"] or "/", "recovery_codes": codes}, token


# ---- Setting up and checking --------------------------------------------------------------------
def secret_being_set_up(request, fresh=False):
    """The new secret this browser is setting up, kept in its session until a first code shows the app has it."""
    secret = None if fresh else decrypt_data(request.session.get(NEW_SECRET, ""))
    if not secret:
        secret = new_secret()
        kept = encrypt_data(secret)
        if not kept:
            raise RuntimeError("The authenticator's secret could not be encrypted.")
        request.session[NEW_SECRET] = kept
    return secret


def new_app_step(request, code):
    """(the encrypted secret being set up, the step this code from it is of). Raises when the code is wrong."""
    kept = request.session.get(NEW_SECRET, "")
    secret = decrypt_data(kept)
    if not secret:
        raise TeamosError("Start the set-up again.", code="set_up_again", status=409)
    step = step_of(secret, cleaned(code))
    if step is None:
        raise TeamosError(WRONG, code="wrong_code", status=400)
    return kept, step


def set_up(request, user, code):
    """Keep the app being set up, once a code from it is right. Returns the recovery codes, to show once. An app
    the person had is replaced, and every browser is asked again."""
    kept, step = new_app_step(request, code)
    codes, hashes = new_recovery_codes(user)
    with transaction.atomic():
        forget(user)
        TwoFactor.objects.create(user=user, secret=kept, last_step=step, recovery_hashes=hashes)
    request.session.pop(NEW_SECRET, None)
    logger.info("Two-factor sign-in was set up for user %s", user.pk)
    return codes


def check(user, code):
    """Raise unless the code is the app's now, or an unused recovery code, which is then used up."""
    typed = cleaned(code)
    with transaction.atomic():
        app = TwoFactor.objects.select_for_update().filter(user=user).first()
        refusal = _check(app, user, typed)
    # Raised out here: the count of wrong codes must be kept.
    if refusal:
        raise refusal


def _check(app, user, typed):
    if app is None:
        return TeamosError(SIGN_IN_AGAIN, code="sign_in_again", status=401)
    now = timezone.now()
    if app.locked_until and app.locked_until > now:
        minutes = max(1, -(-int((app.locked_until - now).total_seconds()) // 60))
        return TeamosError(
            f"Too many wrong codes. Try again in {minutes} minute{'' if minutes == 1 else 's'}.",
            code="locked",
            status=429,
        )
    if not typed:
        return TeamosError("Type the code.", code="wrong_code", status=400)
    secret = decrypt_data(app.secret)
    step = step_of(secret, typed, after=app.last_step) if secret else None
    hashed = recovery_hash(user, typed)
    if step is not None:
        app.last_step = step
    elif hashed in app.recovery_hashes:
        app.recovery_hashes = [h for h in app.recovery_hashes if h != hashed]
        logger.info("A recovery code was used by user %s", user.pk)
    else:
        app.failures += 1
        if app.failures >= MAX_FAILURES:
            app.failures, app.locked_until = 0, now + LOCK
            logger.warning("Two-factor sign-in was locked for user %s", user.pk)
        app.save()
        return TeamosError(WRONG, code="wrong_code", status=400)
    app.failures, app.locked_until = 0, None
    app.save()
    return None


def renew_recovery_codes(user):
    codes, hashes = new_recovery_codes(user)
    TwoFactor.objects.filter(user=user).update(recovery_hashes=hashes, updated_at=timezone.now())
    return codes


def forget(user):
    """Remove a person's app, recovery codes and remembered browsers. Returns whether they had an app."""
    forget_browsers(user)
    return TwoFactor.objects.filter(user=user).delete()[0] > 0


# ---- Remembered browsers ------------------------------------------------------------------------
def remember_browser(request, user):
    token = secrets.token_urlsafe(32)
    RememberedBrowser.objects.filter(user=user, expires_at__lte=timezone.now()).delete()
    RememberedBrowser.objects.create(
        user=user,
        token_hash=_token_hash(token),
        user_agent=request.META.get("HTTP_USER_AGENT", "")[:300],
        expires_at=timezone.now() + REMEMBERED,
    )
    return token


def set_cookie(response, user, token):
    response.set_cookie(
        cookie_of(user),
        token,
        max_age=int(REMEMBERED.total_seconds()),
        httponly=True,
        secure=bool(settings.SESSION_COOKIE_SECURE),
        samesite="Lax",
        domain=settings.SESSION_COOKIE_DOMAIN,
    )


def forget_browsers(user):
    return RememberedBrowser.objects.filter(user=user).delete()[0]


def browsers(user):
    return RememberedBrowser.objects.filter(user=user, expires_at__gt=timezone.now()).count()
