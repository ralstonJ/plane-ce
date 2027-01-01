# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""{$today} in a hook's mapping (intake_hooks.with_builtins): a clock that sends only an address."""

import datetime

import pytest

from plane.db.models import Issue
from plane.teamos.intake_hooks import with_builtins

from .test_intake_hooks import add, send


@pytest.mark.django_db
def test_today_is_the_workspaces_day(claims):
    workspace = claims["project"].workspace
    late = datetime.datetime(2026, 12, 22, 21, 30, tzinfo=datetime.timezone.utc)
    workspace.timezone = "Asia/Dubai"
    assert with_builtins({"email": "a@b.co"}, late, workspace) == {
        "email": "a@b.co",
        "$now": "2026-12-22T21:30:00Z",
        "$today": "2026-12-23",
    }
    workspace.timezone = "UTC"
    assert with_builtins({}, late, workspace)["$today"] == "2026-12-22"


@pytest.mark.django_db
def test_an_address_alone_clocks_in_and_out(claims):
    def hook(name, **changes):
        answer = add(claims, name=name, match_key="clock", **changes)
        assert answer.status_code == 201, answer.json()
        return answer.json()["hook"], answer.json()["secret"]

    key = "{email} {$today}"
    clock_in, in_secret = hook("In", mode="create", mapping={"name": "Shift: {email}", "external_id": key})
    clock_out, out_secret = hook("Out", mode="update", mapping={"external_id": key, "target_date": "{$now}"})
    ana, ben = {"email": "ana@example.com"}, {"email": "ben@example.com"}

    assert send(clock_out, ana, out_secret).status_code == 404
    first = send(clock_in, ana, in_secret)
    assert first.status_code == 201, first.json()
    assert send(clock_in, ana, in_secret).status_code == 409
    assert send(clock_in, ben, in_secret).status_code == 201
    out = send(clock_out, ana, out_secret)
    assert out.status_code == 200, out.json()
    assert out.json()["work_item"]["id"] == first.json()["work_item"]["id"]
    assert Issue.objects.get(id=first.json()["work_item"]["id"]).target_date is not None
