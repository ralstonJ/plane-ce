# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""The API of two-factor sign-in (two_factor.py): the page that asks for the code, a person's own settings, and
God mode's page. Answers with a secret in them are never cached."""

from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response

from . import super_admin, two_factor
from .errors import TeamosError
from .instance import IsInstanceAdmin
from .models import TwoFactor
from .plane import InstanceAdmin, InstanceConfiguration, User, invalidate_cache_directly
from .views import TeamosView


def said(request, key):
    return request.data.get(key) if isinstance(request.data, dict) else None


def answer(body):
    response = Response(body, status=status.HTTP_200_OK)
    response["Cache-Control"] = "no-store"
    return response


class SecondStepView(TeamosView):
    """/api/teamos/second-step/, for the sign-in that waits in this browser. GET: whose it is, and "next": "code",
    or "set_up" with the app's key and QR code. POST {code, remember}: signs in; "redirect" is where to go on to,
    and "recovery_codes" are the codes to show, once, after a set-up."""

    permission_classes = [AllowAny]

    def get(self, request):
        return answer(two_factor.Waiting(request).details())

    def post(self, request):
        waiting = two_factor.Waiting(request)
        body, token = waiting.finish(said(request, "code"), said(request, "remember"))
        response = answer(body)
        if token:
            two_factor.set_cookie(response, waiting.user, token)
        return response


class InstanceSecondStep(SecondStepView):
    """/api/teamos/instances/second-step/: the same for God mode, whose session Plane reads for an address with
    "instances" in it."""


class MyTwoFactor(TeamosView):
    """/api/teamos/two-factor/, a signed-in person's own. GET: whether it is on, whether they may turn it off, the
    recovery codes left and the browsers remembered. POST {action, code}:

    - "start": a new app's key and QR code. "confirm" (code: from the new app; current: from the one they have, when
      they have one): keeps it, and answers the recovery codes.
    - "recovery_codes" (code): new ones, in place of the old.
    - "forget_browsers": every browser is asked again.
    - "turn_off" (code): refused while God mode requires it."""

    def state(self, user, **more):
        app = two_factor.of(user)
        return answer(
            {
                "on": app is not None,
                "required": two_factor.required(),
                "recovery_codes_left": len(app.recovery_hashes) if app else 0,
                "browsers": two_factor.browsers(user),
                **more,
            }
        )

    def get(self, request):
        return self.state(request.user)

    def post(self, request):
        user, action, code = request.user, said(request, "action"), said(request, "code")
        if action == "start":
            return answer({"app": two_factor.for_the_app(user, two_factor.secret_being_set_up(request, fresh=True))})
        if action == "confirm":
            # The new app's code first: a wrong one must not use up the code of the app they have.
            two_factor.new_app_step(request, code)
            if two_factor.of(user):
                two_factor.check(user, said(request, "current"))
            return self.state(user, recovery_codes=two_factor.set_up(request, user, code))
        if action == "forget_browsers":
            two_factor.forget_browsers(user)
            return self.state(user)
        if action not in ("recovery_codes", "turn_off"):
            raise TeamosError("There is no such action.", code="invalid", status=400)
        if two_factor.of(user) is None:
            raise TeamosError("Two-factor sign-in is not on for your account.", code="not_on", status=409)
        if action == "recovery_codes":
            two_factor.check(user, code)
            return self.state(user, recovery_codes=two_factor.renew_recovery_codes(user))
        if two_factor.required():
            raise TeamosError("Your administrator requires two-factor sign-in.", code="required", status=403)
        two_factor.check(user, code)
        two_factor.forget(user)
        return self.state(user)


class InstanceTwoFactor(TeamosView):
    """/api/teamos/instances/two-factor/, for God mode. GET: whether everyone must have it, and the people who may
    sign in, with who has it on. POST {required}: turns the requirement on or off. POST {reset: user id}: removes a
    person's app, so that they set one up at their next sign-in."""

    permission_classes = [IsAuthenticated, IsInstanceAdmin]

    def state(self, request):
        admins = set(InstanceAdmin.objects.values_list("user_id", flat=True))
        on = set(TwoFactor.objects.values_list("user_id", flat=True))
        people = User.objects.filter(is_bot=False, is_active=True).order_by("email")
        return answer(
            {
                "required": two_factor.required(),
                "people": [
                    {
                        "id": str(p.pk),
                        "email": p.email,
                        "name": f"{p.first_name} {p.last_name}".strip() or p.display_name,
                        "is_instance_admin": p.pk in admins,
                        "on": p.pk in on,
                        "can_reset": p.pk in on and self.refusal(request.user, p, p.pk in admins) is None,
                    }
                    for p in people
                ],
            }
        )

    @staticmethod
    def refusal(by, person, is_admin):
        if by.pk == person.pk:
            return "You can't reset your own two-factor sign-in here. Change it in the web app, in Profile › Security."
        if is_admin and not super_admin.is_super_admin(by.pk):
            return "Only the super admin can reset another instance admin's two-factor sign-in."
        return None

    def get(self, request):
        return self.state(request)

    def post(self, request):
        wanted, reset = said(request, "required"), said(request, "reset")
        if isinstance(wanted, bool):
            InstanceConfiguration.objects.update_or_create(
                key=two_factor.REQUIRED,
                defaults={"value": "1" if wanted else "0", "category": "AUTHENTICATION", "is_encrypted": False},
            )
            invalidate_cache_directly(path="/api/instances/configurations/", user=False, request=request)
            two_factor.logger.info("Two-factor sign-in required: %s, set by user %s", wanted, request.user.pk)
        elif isinstance(reset, str):
            person = next((p for p in User.objects.filter(is_bot=False) if str(p.pk) == reset), None)
            if person is None:
                raise TeamosError("There is no such person.", code="not_found", status=404)
            is_admin = InstanceAdmin.objects.filter(user=person).exists()
            if refusal := self.refusal(request.user, person, is_admin):
                raise TeamosError(refusal, code="not_allowed", status=403)
            two_factor.forget(person)
            two_factor.logger.info("Two-factor sign-in of user %s was reset by user %s", person.pk, request.user.pk)
        else:
            raise TeamosError("Say what to change.", code="invalid", status=400)
        return self.state(request)
