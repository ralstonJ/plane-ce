# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""A person's name is the company's, kept in the org chart (ADR 0024).

- Plane's profile settings let everyone change their own first and last name (PATCH /api/users/me/). Once an
  account has a name (the one typed when inviting them, ADR 0022), only the instance admin changes their own
  there: settings_guard asks refusal() first, and anyone else is refused with the reason. An account with no first
  name yet (one made before names were asked) still gives itself one, as Plane's onboarding asks.
- Changing a person's name in the chart (People, "Change") changes the first and last name of their login in
  Plane too (copy_to_login(), called by people.py): its first word is the first name, the rest the last.
"""

import json

from django.db import transaction
from django.http import JsonResponse, QueryDict

from .members import is_instance_admin
from .plane import User, invalidate_cache_directly

NAME_LOCKED = "NAME_LOCKED"
LOCKED = (
    "Your first and last name come from the company's org chart, so they are not changed here. Whoever keeps the "
    "chart changes them on your page under People."
)
NOT_JSON = (
    "Your profile could not be saved: send it as JSON, so it can be checked that your first and last name, which "
    "come from the company's org chart, are not changed."
)
FIELDS = ("first_name", "last_name")
# Plane's own tests change names in profile settings: plane_tests.py turns this off for them only.
FROM_THE_CHART = True


def clean(value):
    return " ".join(value.split()) if isinstance(value, str) else ""


def split(full_name):
    """A name typed as one (the chart's): its first word, and the rest."""
    words = clean(full_name).split(" ", 1)
    return words[0], (words[1] if len(words) > 1 else "")


def fields_of(request):
    """The body Plane's view will read: JSON, or a form (Plane's views parse both); {} for an unreadable JSON body,
    which Plane's own view answers; None for any other body (multipart, for one), whose fields are not read here."""
    if not request.body:
        return {}
    if request.content_type == "application/x-www-form-urlencoded":
        return QueryDict(request.body, encoding=request.encoding).dict()
    if request.content_type != "application/json":
        return None
    try:
        return json.loads(request.body)
    except ValueError:
        return {}


def refusal(request):
    """None, or 403 with the reason for a change of one's own first or last name in Plane's profile settings
    (PATCH /api/users/me/) by anyone but the instance admin, once the account has a name."""
    user = request.user
    if request.method != "PATCH" or not user.is_authenticated or request.path.rstrip("/") != "/api/users/me":
        return None
    if not FROM_THE_CHART or not clean(user.first_name) or is_instance_admin(user.id):
        return None
    body = fields_of(request)
    if body is None:
        return JsonResponse({"error": NOT_JSON, "error_code": NAME_LOCKED, "fields": list(FIELDS)}, status=403)
    if not isinstance(body, dict):
        return None
    changed = [key for key in FIELDS if key in body and clean(body[key]) != clean(getattr(user, key))]
    if not changed:
        return None
    return JsonResponse({"error": LOCKED, "error_code": NAME_LOCKED, "fields": changed}, status=403)


def copy_to_login(request, workspace, user_id, full_name):
    """The person's login takes the chart's name: first word as the first name, the rest as the last, and Plane's
    cached member lists are read again. Returns whether it changed."""
    if not user_id:
        return False
    first, last = split(full_name)
    if not first:
        return False
    user = User.objects.filter(id=user_id).first()
    if user is None or (user.first_name, user.last_name) == (first, last):
        return False
    user.first_name, user.last_name = first[:255], last[:255]
    user.save(update_fields=["first_name", "last_name"])

    def refresh():
        for path in (f"/api/workspaces/{workspace.slug}/members/", "/api/users/me/"):
            invalidate_cache_directly(path=path, user=False, request=request, multiple=True)

    transaction.on_commit(refresh)
    return True
