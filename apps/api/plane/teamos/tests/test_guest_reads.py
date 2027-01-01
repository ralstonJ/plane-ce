# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""A guest reads through TeamOS what Plane lets them read (work_items.require_read): in a project that does not
show guests everything, a guest sees the fields and the goal of the work items they created, and of no others."""

import pytest

from plane.db.models import Issue, ProjectMember

from .harbour import client_for

GUEST_ONLY = "You are a guest of the Claims project, so you see only the work items you created there."


@pytest.fixture
def guests(claims):
    """The newcomer is a guest of Claims, with a work item of their own beside one the head made."""
    ProjectMember.objects.create(project=claims["project"], workspace=claims["ws"], member=claims["newcomer"], role=5)
    made = {}
    for who in ("head", "newcomer"):
        item = Issue.objects.create(
            name=f"By {who}", project=claims["project"], workspace=claims["ws"], state=claims["todo"]
        )
        Issue.objects.filter(id=item.id).update(created_by=claims[who])
        made[who] = item
    return {**claims, "items": made}


def read(guests, who, item, what):
    base = f"/api/teamos/workspaces/harbour/projects/{guests['project'].id}/work-items/{guests['items'][item].id}/"
    return client_for(guests[who]).get(f"{base}{what}/")


@pytest.mark.django_db
@pytest.mark.parametrize("what", ["fields", "goal"])
class TestAGuestReadsTheirOwnWorkItems:
    def test_not_another_person_s(self, guests, what):
        answer = read(guests, "newcomer", "head", what)
        assert (answer.status_code, answer.json()["error"]) == (403, GUEST_ONLY)

    def test_their_own(self, guests, what):
        assert read(guests, "newcomer", "newcomer", what).status_code == 200

    def test_every_one_in_a_project_that_shows_guests_everything(self, guests, what):
        guests["project"].guest_view_all_features = True
        guests["project"].save(update_fields=["guest_view_all_features"])
        assert read(guests, "newcomer", "head", what).status_code == 200

    def test_a_member_still_reads_every_one(self, guests, what):
        assert read(guests, "handler", "head", what).status_code == 200
        assert read(guests, "handler", "newcomer", what).status_code == 200

    def test_someone_outside_the_project_reads_none(self, guests, what):
        ProjectMember.objects.filter(project=guests["project"], member=guests["newcomer"]).update(is_active=False)
        answer = read(guests, "newcomer", "newcomer", what)
        assert answer.status_code == 403
        assert answer.json()["error"].startswith("You are not a member of the Claims project")
