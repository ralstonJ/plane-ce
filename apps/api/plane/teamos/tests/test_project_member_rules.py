# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Plane's public API changes and removes a project's members by the web app's rules (project_member_rules.py)."""

import pytest
from rest_framework.test import APIClient

from plane.db.models import APIToken, ProjectMember
from plane.teamos import project_member_rules as rules

from .conftest import make_project


@pytest.fixture
def project(company):
    """A project with two admins who are plain members of the workspace (head, handler), a member (newcomer), and
    the workspace's admin as a member of it."""
    made = make_project(company)
    rows = {
        who: ProjectMember.objects.create(project=made, member=company[who], workspace=company["ws"], role=role)
        for who, role in (("head", 20), ("handler", 20), ("newcomer", 15), ("admin", 15))
    }
    return {**company, "project": made, "rows": rows}


def key(project, who):
    token = APIToken.objects.create(user=project[who], label="test", user_type=0)
    client = APIClient()
    client.credentials(HTTP_X_API_KEY=token.token)
    return client


def at(project, who):
    return f"/api/v1/workspaces/harbour/projects/{project['project'].id}/project-members/{project['rows'][who].id}/"


def row(project, who):
    return ProjectMember.objects.get(id=project["rows"][who].id)


def said(answer):
    return answer.status_code, answer.json().get("error")


@pytest.mark.django_db
class TestChangingARole:
    def test_a_project_admin_cannot_demote_an_equal_admin(self, project):
        answer = key(project, "head").patch(at(project, "handler"), {"role": 5}, format="json")
        assert said(answer) == (403, rules.EQUAL_OR_HIGHER)
        assert row(project, "handler").role == 20

    def test_a_project_admin_cannot_make_someone_an_admin(self, project):
        answer = key(project, "head").patch(at(project, "newcomer"), {"role": 20}, format="json")
        assert said(answer) == (403, rules.ASSIGN_EQUAL_OR_HIGHER)
        assert row(project, "newcomer").role == 15

    def test_a_project_admin_cannot_change_their_own_role(self, project):
        answer = key(project, "head").patch(at(project, "head"), {"role": 15}, format="json")
        assert said(answer) == (400, rules.OWN_ROLE)
        assert row(project, "head").role == 20

    def test_a_project_admin_still_changes_a_lower_role_to_a_lower_one(self, project):
        answer = key(project, "head").patch(at(project, "newcomer"), {"role": 5}, format="json")
        assert answer.status_code == 200
        assert row(project, "newcomer").role == 5

    def test_a_workspace_admin_is_not_held_by_these(self, project):
        assert key(project, "admin").patch(at(project, "handler"), {"role": 15}, format="json").status_code == 200
        assert key(project, "admin").patch(at(project, "newcomer"), {"role": 20}, format="json").status_code == 200
        assert (row(project, "handler").role, row(project, "newcomer").role) == (15, 20)

    def test_a_membership_is_not_given_to_another_person(self, project):
        answer = key(project, "admin").patch(at(project, "newcomer"), {"member": str(project["hr"].id)}, format="json")
        assert said(answer) == (400, rules.ANOTHER_PERSON)
        assert row(project, "newcomer").member_id == project["newcomer"].id


@pytest.mark.django_db
class TestRemoving:
    def test_nobody_removes_themself(self, project):
        answer = key(project, "head").delete(at(project, "head"))
        assert said(answer) == (400, rules.REMOVE_SELF)
        assert row(project, "head").is_active

    def test_a_lower_role_does_not_remove_a_higher_one(self, project):
        """The workspace's admin is a member of the project: the web app refuses them an admin of it too."""
        answer = key(project, "admin").delete(at(project, "head"))
        assert said(answer) == (400, rules.REMOVE_HIGHER)
        assert row(project, "head").is_active

    def test_an_admin_still_removes_an_equal_or_a_lower_one(self, project):
        assert key(project, "head").delete(at(project, "newcomer")).status_code == 204
        assert key(project, "head").delete(at(project, "handler")).status_code == 204
        assert not row(project, "newcomer").is_active and not row(project, "handler").is_active
