# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""The company's industry and working week, and Plane's time zone, given on God mode's Create workspace
form (company.py, and the marked lines in Plane's God mode create view)."""

from unittest.mock import patch

import pytest
from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APIClient

from plane.db.models import User, Workspace
from plane.license.models import Instance, InstanceAdmin
from plane.teamos import workspace_settings
from plane.teamos.models import Audit, Setting

GOD_MODE = "/api/instances/workspaces/"
CHOICES = "/api/teamos/instances/company-choices/"
WEEK = {"days": ["mon", "tue", "wed", "thu", "sun"], "start": "08:00", "end": "17:00"}
COMPANY = {"industry": "Insurance", "working_week": WEEK}


@pytest.fixture(autouse=True)
def fresh_cache():
    """Plane keeps its instance answer in the cache; each test starts without it."""
    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def god_mode(db):
    """The instance admin, signed in to God mode, on an installation with no workspace yet."""
    instance = Instance.objects.create(
        instance_name="", instance_id="teamos-test", current_version="0", last_checked_at=timezone.now()
    )
    user = User.objects.create(email="root@teamos.invalid", username="root", first_name="Root")
    InstanceAdmin.objects.create(instance=instance, user=user, role=20)
    client = APIClient()
    client.force_authenticate(user=user)
    return client


def create(client, **extra):
    with patch("plane.bgtasks.workspace_seed_task.workspace_seed.delay"):
        return client.post(GOD_MODE, {"name": "Harbour", "slug": "harbour", **extra}, format="json")


@pytest.mark.django_db
class TestCreatingTheWorkspace:
    def test_it_starts_with_the_answers_and_plane_s_time_zone(self, god_mode):
        answer = create(god_mode, timezone="Asia/Dubai", teamos_company=COMPANY)
        assert answer.status_code == 201
        workspace = Workspace.objects.get(slug="harbour")
        assert workspace.timezone == "Asia/Dubai"
        values = workspace_settings.values_of(workspace)
        assert (values["industry"], values["working_week"]) == ("Insurance", WEEK)
        row = Audit.objects.get(workspace=workspace, area="settings")
        assert row.summary == (
            'Set from the Create workspace form: Industry, none → "Insurance"; '
            "Working days and hours, Monday to Friday, 09:00 to 18:00 → Sunday to Thursday, 08:00 to 17:00"
        )
        assert row.actor_name == "root"

    def test_a_week_left_at_its_default_writes_only_the_industry(self, god_mode):
        default_week = workspace_settings.SETTINGS["working_week"].default
        answer = create(god_mode, teamos_company={"industry": "Insurance", "working_week": default_week})
        assert answer.status_code == 201
        workspace = Workspace.objects.get(slug="harbour")
        assert workspace.timezone == "UTC"
        assert list(Setting.objects.filter(workspace=workspace).values_list("key", flat=True)) == ["industry"]
        row = Audit.objects.get(workspace=workspace, area="settings")
        assert row.summary == 'Set from the Create workspace form: Industry, none → "Insurance"'

    def test_without_them_plane_s_own_request_is_unchanged(self, god_mode):
        assert create(god_mode).status_code == 201
        assert not Setting.objects.exists()

    @pytest.mark.parametrize(
        ("company", "reason"),
        [
            ({**COMPANY, "country": "AE"}, "teamos_company has no country: it holds industry and working_week."),
            ({**COMPANY, "industry": "Space travel"}, "Industry: pick one from the list."),
            ({**COMPANY, "industry": ""}, "Industry: pick one from the list."),
            ({"working_week": WEEK}, "Industry: required."),
            ({}, "Industry and Working days and hours: required."),
            (
                {**COMPANY, "working_week": {**WEEK, "days": []}},
                "Working days and hours: pick at least one working day.",
            ),
            (
                {**COMPANY, "working_week": {**WEEK, "end": "07:00"}},
                "Working days and hours: the day ends after it starts.",
            ),
            (
                {**COMPANY, "colour": "red"},
                "teamos_company has no colour: it holds industry and working_week.",
            ),
            ("Insurance", "Send teamos_company as an object: industry and working_week."),
        ],
    )
    def test_one_that_does_not_pass_refuses_before_the_workspace_is_made(self, god_mode, company, reason):
        answer = create(god_mode, teamos_company=company)
        assert answer.status_code == 400
        assert answer.json()["error"] == reason
        assert not Workspace.objects.filter(slug="harbour").exists()

    def test_a_time_zone_plane_does_not_know_is_plane_s_refusal(self, god_mode):
        answer = create(god_mode, timezone="Mars/Olympus", teamos_company=COMPANY)
        assert answer.status_code == 400
        assert not Workspace.objects.filter(slug="harbour").exists()


@pytest.mark.django_db
class TestTheLists:
    def test_the_instance_admin_reads_them(self, god_mode):
        body = god_mode.get(CHOICES).json()
        assert "Asia/Dubai" in body["timezones"]
        assert body["industries"] == list(workspace_settings.INDUSTRIES)

    def test_only_the_instance_admin(self, db):
        user = User.objects.create(email="someone@teamos.invalid", username="someone")
        client = APIClient()
        client.force_authenticate(user=user)
        assert client.get(CHOICES).status_code == 403
