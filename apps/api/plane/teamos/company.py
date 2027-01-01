# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""The company's time zone, industry and working days and hours, asked on God mode's "Create workspace" form, where
the workspace's name is first set (apps/admin/teamos/components/company-fields.tsx).

The form sends them with Plane's own fields, in one request to Plane's create view (POST /api/instances/workspaces/):
"teamos_company", {"industry": "Insurance", "working_week": {...}}, and Plane's own "timezone", which Plane's
serializer checks and saves on the workspace as it does any of its fields. Plane's
view calls workspaces.room(request.data) before it creates the workspace, and a value that does not pass refuses
the request with the reason (refusal()); after it, workspaces.created() saves them as the workspace's settings
(workspace_settings.py) with one audit row (start()). A request without them (Plane's web app, or a call of the API)
leaves the defaults. After that they are changed on Plane's General settings page.
"""

import pytz
from rest_framework import status
from rest_framework.response import Response

from . import workspace_settings
from .errors import TeamosError

FIELD = "teamos_company"
KEYS = ("industry", "working_week")


def answers(data):
    """{key: value} of the company's answers in a create request, each as stored; TeamosError with the reason at
    the first that does not pass. Both are required when it sends any."""
    sent = data.get(FIELD) if hasattr(data, "get") else None
    if sent is None:
        return {}
    if not isinstance(sent, dict):
        raise TeamosError(f"Send {FIELD} as an object: industry and working_week.", code="invalid")
    unknown = sorted(set(sent) - set(KEYS))
    if unknown:
        raise TeamosError(f"{FIELD} has no {', '.join(unknown)}: it holds industry and working_week.")
    missing = [workspace_settings.SETTINGS[key].label for key in KEYS if key not in sent]
    if missing:
        raise TeamosError(f"{' and '.join(missing)}: required.")
    return {key: workspace_settings.clean(key, sent[key]) for key in KEYS}


def refusal(data):
    """For Plane's create view, before the workspace is made: the refusal in Plane's own error shape, or None."""
    try:
        answers(data)
    except TeamosError as failure:
        body = {"error": str(failure.detail), "error_code": "TEAMOS_COMPANY_INVALID"}
        if fields := failure.extra.get("fields"):
            body["fields"] = fields
        return Response(body, status=status.HTTP_400_BAD_REQUEST)
    return None


def start(workspace, user, data):
    """The new workspace's industry and working week, as its settings; nothing when none was sent."""
    wanted = answers(data)
    if wanted:
        workspace_settings.start_with(workspace, user, wanted, "the Create workspace form")


def choices():
    """What the Create workspace form offers: the time zones (pytz's common ones, Plane's own list) and the
    industries."""
    return {
        "timezones": list(pytz.common_timezones),
        "industries": list(workspace_settings.INDUSTRIES),
    }
