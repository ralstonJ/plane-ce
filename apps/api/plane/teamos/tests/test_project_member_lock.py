# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""The instance admin stays in the projects they are in (members.py): not removed, not leaving, and not taken
out by a change that removes without saying so: the web app's PATCH that switches the membership off, and the
public API's that gives the row to someone else."""

import pytest
from rest_framework.test import APIClient

from plane.db.models import APIToken, ProjectMember
from plane.teamos.members import PROJECT_LEAVE_LOCKED, PROJECT_REMOVE_LOCKED

from .conftest import make_project
from .harbour import client_for

LOCKED = {"error": PROJECT_REMOVE_LOCKED, "error_code": "INSTANCE_ADMIN_LOCKED"}


@pytest.fixture
def project(company):
    """A project with the instance admin (hr) and the head as members, and the workspace's admin as its admin."""
    made = make_project(company)
    rows = {
        who: ProjectMember.objects.create(project=made, member=company[who], workspace=company["ws"], role=role)
        for who, role in (("hr", 15), ("head", 15), ("admin", 20))
    }
    return {**company, "project": made, "rows": rows}


def web(project, who):
    return f"/api/workspaces/harbour/projects/{project['project'].id}/members/{project['rows'][who].id}/"


def public(project, who):
    return f"/api/v1/workspaces/harbour/projects/{project['project'].id}/project-members/{project['rows'][who].id}/"


def with_key(project, who):
    token = APIToken.objects.create(user=project[who], label="test", user_type=0)
    client = APIClient()
    client.credentials(HTTP_X_API_KEY=token.token)
    return client


def still_in(project, who):
    row = ProjectMember.objects.get(id=project["rows"][who].id)
    return row.is_active and row.member_id == project[who].id


@pytest.mark.django_db
class TestTheInstanceAdminStaysInAProject:
    def test_an_admin_cannot_remove_them(self, project):
        answer = client_for(project["admin"]).delete(web(project, "hr"))
        assert (answer.status_code, answer.json()) == (403, LOCKED)
        assert still_in(project, "hr")

    @pytest.mark.parametrize("off", [False, "false", 0, None])
    def test_an_admin_cannot_switch_their_membership_off(self, project, off):
        answer = client_for(project["admin"]).patch(web(project, "hr"), {"is_active": off}, format="json")
        assert (answer.status_code, answer.json()) == (403, LOCKED)
        assert still_in(project, "hr")

    def test_their_project_role_is_still_plane_s_to_change(self, project):
        answer = client_for(project["admin"]).patch(web(project, "hr"), {"role": 5}, format="json")
        assert answer.status_code == 200
        assert ProjectMember.objects.get(id=project["rows"]["hr"].id).role == 5
        assert still_in(project, "hr")

    def test_another_member_is_still_switched_off(self, project):
        answer = client_for(project["admin"]).patch(web(project, "head"), {"is_active": False}, format="json")
        assert answer.status_code == 200
        assert not still_in(project, "head")

    def test_they_cannot_leave(self, project):
        answer = client_for(project["hr"]).post(
            f"/api/workspaces/harbour/projects/{project['project'].id}/members/leave/"
        )
        assert (answer.status_code, answer.json()["error"]) == (403, PROJECT_LEAVE_LOCKED)
        assert still_in(project, "hr")


@pytest.mark.django_db
class TestThePublicApi:
    def test_a_key_cannot_remove_them(self, project):
        answer = with_key(project, "admin").delete(public(project, "hr"))
        assert (answer.status_code, answer.json()) == (403, LOCKED)
        assert still_in(project, "hr")

    def test_a_key_cannot_give_their_row_to_someone_else(self, project):
        answer = with_key(project, "admin").patch(
            public(project, "hr"), {"member": str(project["handler"].id)}, format="json"
        )
        assert (answer.status_code, answer.json()) == (403, LOCKED)
        assert still_in(project, "hr")

    def test_a_key_still_changes_their_project_role(self, project):
        answer = with_key(project, "admin").patch(public(project, "hr"), {"role": 5}, format="json")
        assert answer.status_code == 200
        assert still_in(project, "hr")

    def test_naming_the_same_person_changes_nothing(self, project):
        answer = with_key(project, "admin").patch(
            public(project, "hr"), {"member": str(project["hr"].id), "role": 15}, format="json"
        )
        assert answer.status_code == 200
        assert still_in(project, "hr")
