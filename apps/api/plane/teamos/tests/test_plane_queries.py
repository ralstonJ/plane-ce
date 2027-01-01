# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""What TeamOS corrects in Plane's own queries: figures and filters that were wrong, and one query for each row."""

import datetime
from unittest.mock import patch

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from plane.bgtasks import issue_automation_task
from plane.db.models import Issue, IssueAssignee, IssueSubscriber, Notification, ProjectMember, State

from .conftest import make_project
from .harbour import client_for

BASE = "/api/workspaces/harbour/"


@pytest.fixture
def places(company):
    """Two projects, with the head and the handler in both."""
    made = [make_project(company, name=n, identifier=n.upper()) for n in ("One", "Two")]
    for project in made:
        for who in ("head", "handler"):
            ProjectMember.objects.get_or_create(
                project=project, member=company[who], workspace=company["ws"], defaults={"role": 15}
            )
    return {**company, "one": made[0], "two": made[1]}


def item(places, project, name, by="head", to=(), group="unstarted"):
    state = State.objects.get(project=project, group=group)
    made = Issue.objects.create(name=name, project=project, workspace=places["ws"], state=state)
    Issue.objects.filter(id=made.id).update(created_by=places[by])
    for who in to:
        IssueAssignee.objects.create(issue=made, assignee=places[who], project=project, workspace=places["ws"])
    return made


@pytest.mark.django_db
class TestPlanesQueries:
    def test_the_projects_last_numbers_come_with_them(self, places):
        for name in ("a", "b"):
            item(places, places["one"], name)
        with CaptureQueriesContext(connection) as queries:
            rows = client_for(places["head"]).get(f"{BASE}projects/details/").json()
        numbers = {row["name"]: row["next_work_item_sequence"] for row in rows}
        assert (numbers["One"], numbers["Two"]) == (3, 1)
        assert sum('"issue_sequences"' in q["sql"] for q in queries) == 1

    def test_the_figures_of_a_profile_count_a_work_item_once(self, places):
        one = places["one"]
        item(places, one, "Shared", to=("head", "handler", "hr"))
        item(places, one, "Closed", to=("head",), group="completed")
        Issue.objects.filter(name="Closed").update(completed_at=timezone.now())
        item(places, one, "Deleted", to=("head",)).delete()
        left = item(places, one, "Handed over", by="handler", to=("head",))
        IssueAssignee.objects.get(issue=left).delete()
        url = f"{BASE}user-profile/{places['head'].id}/"
        rows = {str(row["id"]): row for row in client_for(places["handler"]).get(url).json()["project_data"]}
        kinds = ("created_issues", "assigned_issues", "completed_issues", "pending_issues")
        assert [rows[str(one.id)][kind] for kind in kinds] == [2, 2, 1, 1]
        assert [rows[str(places["two"].id)][kind] for kind in kinds] == [0, 0, 0, 0]

    def test_subscribed_leaves_out_what_is_assigned(self, places):
        one, head = places["one"], places["head"]
        mine = item(places, one, "Mine", by="handler", to=("head",))
        watched = item(places, one, "Watched", by="handler", to=("handler",))
        for issue in (mine, watched):
            IssueSubscriber.objects.create(issue=issue, subscriber=head, project=one, workspace=places["ws"])
            Notification.objects.create(
                workspace=places["ws"],
                project=one,
                receiver=head,
                entity_name="issue",
                entity_identifier=issue.id,
                sender="in_app:issue_activities:subscribed",
                title=issue.name,
            )

        def listed(kind):
            return [n["title"] for n in client_for(head).get(f"{BASE}users/notifications/", {"type": kind}).json()]

        assert listed("subscribed") == ["Watched"]
        assert listed("assigned") == ["Mine"]

    def test_old_work_items_close_into_their_own_projects_state(self, places):
        one, two = places["one"], places["two"]
        type(one).objects.filter(id__in=[one.id, two.id]).update(close_in=1, default_state=None)
        # Two has no cancelled state: its work items stay as they are.
        State.objects.filter(project=two, group="cancelled").delete()
        old = [item(places, project, "Old") for project in (one, two)]
        Issue.objects.filter(id__in=[i.id for i in old]).update(updated_at=timezone.now() - datetime.timedelta(days=90))
        with patch.object(issue_automation_task.issue_activity, "delay"):
            issue_automation_task.close_old_issues()
        for issue in old:
            issue.refresh_from_db()
        assert (old[0].state.project_id, old[0].state.group) == (one.id, "cancelled")
        assert (old[1].state.project_id, old[1].state.group) == (two.id, "unstarted")
