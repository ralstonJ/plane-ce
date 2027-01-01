# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""The filter a person starts with on a project's work items (work_item_filters.py)."""

import json

import pytest

from plane.db.models import Issue, IssueAssignee, Project, ProjectMember, ProjectUserProperty
from plane.teamos.models import StartingFilter

from .conftest import add_colleague
from .harbour import client_for


def url(claims):
    return f"/api/workspaces/harbour/projects/{claims['project'].id}/user-properties/"


def filter_of(claims, someone):
    """The filter Plane's Work items page opens the project with, for this person."""
    answer = client_for(someone).get(url(claims))
    assert answer.status_code == 200, answer.json()
    return answer.json()["rich_filters"]


def assigned_to(someone):
    return {"and": [{"assignee_id__in": str(someone.id)}]}


@pytest.mark.contract
@pytest.mark.django_db
def test_someone_who_is_no_admin_starts_with_the_work_items_assigned_to_them(claims):
    hugo, lena = claims["handler"], claims["head"]
    assert filter_of(claims, hugo) == assigned_to(hugo)
    # Lena is the project's admin, and no admin of the workspace.
    assert filter_of(claims, lena) == assigned_to(lena)
    # It is a start, not a rule: cleared, it stays cleared.
    cleared = client_for(hugo).patch(url(claims), {"rich_filters": {}}, format="json")
    assert cleared.status_code == 200, cleared.json()
    assert filter_of(claims, hugo) == {}
    assert StartingFilter.objects.filter(project=claims["project"]).count() == 2


@pytest.mark.django_db
def test_planes_list_takes_the_filter(claims):
    hugo, ws, project = claims["handler"], claims["ws"], claims["project"]
    mine = Issue.objects.create(name="Mine", project=project, workspace=ws, state=claims["todo"])
    IssueAssignee.objects.create(issue=mine, assignee=hugo, project=project, workspace=ws)
    Issue.objects.create(name="Somebody's", project=project, workspace=ws, state=claims["todo"])
    listed = client_for(hugo).get(
        f"/api/workspaces/harbour/projects/{project.id}/issues/", {"filters": json.dumps(filter_of(claims, hugo))}
    )
    assert listed.status_code == 200, listed.json()
    assert listed.json()["total_count"] == 1


@pytest.mark.django_db
def test_an_admin_starts_with_no_filter(claims):
    ProjectMember.objects.create(project=claims["project"], workspace=claims["ws"], member=claims["admin"], role=20)
    assert filter_of(claims, claims["admin"]) == {}
    # Harper is the instance admin.
    assert filter_of(claims, claims["hr"]) == {}


@pytest.mark.django_db
def test_a_filter_they_have_is_kept(claims):
    hugo = claims["handler"]
    urgent = {"and": [{"priority__in": "urgent"}]}
    ProjectUserProperty.objects.filter(project=claims["project"], user=hugo).update(rich_filters=urgent)
    assert filter_of(claims, hugo) == urgent
    # Cleared afterwards, it is not started for them: that was done.
    client_for(hugo).patch(url(claims), {"rich_filters": {}}, format="json")
    assert filter_of(claims, hugo) == {}


@pytest.mark.django_db
def test_a_guest_who_sees_what_they_made_is_left_as_plane_has_them(claims):
    project, ws = claims["project"], claims["ws"]
    june, july = add_colleague(claims), add_colleague(claims, "july")
    ProjectMember.objects.create(project=project, workspace=ws, member=june, role=5)
    assert filter_of(claims, june) == {}
    # A project that shows its guests every work item starts them as it does a member.
    Project.objects.filter(id=project.id).update(guest_view_all_features=True)
    ProjectMember.objects.create(project=project, workspace=ws, member=july, role=5)
    assert filter_of(claims, july) == assigned_to(july)
