# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""What TeamOS corrects in Plane's notifications (plane/bgtasks/notification_task.py): the email for a mention in
a work item's description is for the person mentioned. It went to the last of the work item's subscribers, and
to nobody when there was none."""

import json

import pytest

from plane.bgtasks.notification_task import notifications
from plane.db.models import (
    EmailNotificationLog,
    Issue,
    IssueActivity,
    IssueSubscriber,
    Notification,
    ProjectMember,
    State,
    UserNotificationPreference,
)

from .conftest import make_project

MENTION = (
    '<p>Please check <mention-component entity_name="user_mention" entity_identifier="{}"></mention-component></p>'
)


@pytest.fixture
def mentioning(company):
    """A work item of a project the head, the handler and the HR officer are in. All three take mention emails."""
    project = make_project(company, name="One", identifier="ONE")
    for who in ("head", "handler", "hr"):
        ProjectMember.objects.get_or_create(
            project=project, member=company[who], workspace=company["ws"], defaults={"role": 15}
        )
        UserNotificationPreference.objects.update_or_create(
            user=company[who], workspace=None, project=None, defaults={"mention": True}
        )
    state = State.objects.get(project=project, group="unstarted")
    issue = Issue.objects.create(name="Survey", project=project, workspace=company["ws"], state=state)
    return {**company, "project": project, "issue": issue}


def mention(places, who, by="head", recorded=True):
    """The head saves the description with a mention of `who`. recorded: Plane wrote the description's change
    in the history just before, as it does for the first change of a description in a row."""
    issue, project, actor = places["issue"], places["project"], places[by]
    activity = {
        "id": None,
        "verb": "updated",
        "field": "description",
        "actor_id": str(actor.id),
        "old_value": "<p></p>",
        "new_value": "",
        "issue_comment": None,
        "created_at": "2026-12-31T08:00:00Z",
        "issue_detail": {"id": str(issue.id), "name": issue.name},
    }
    if recorded:
        IssueActivity.objects.create(
            issue=issue, project=project, workspace=places["ws"], actor=actor, verb="updated", field="description"
        )
    notifications(
        type="issue.activity.updated",
        issue_id=str(issue.id),
        project_id=str(project.id),
        actor_id=str(actor.id),
        subscriber=True,
        issue_activities_created=json.dumps([activity]),
        requested_data=json.dumps({"description_html": MENTION.format(places[who].id)}),
        current_instance=json.dumps({"description_html": "<p></p>"}),
    )


def emailed(places):
    return set(
        EmailNotificationLog.objects.filter(entity_identifier=places["issue"].id).values_list("receiver_id", flat=True)
    )


@pytest.mark.django_db
class TestAMentionInADescription:
    @pytest.mark.parametrize("recorded", [True, False])
    def test_the_email_is_for_the_person_mentioned_not_a_subscriber(self, mentioning, recorded):
        IssueSubscriber.objects.create(
            issue=mentioning["issue"],
            project=mentioning["project"],
            workspace=mentioning["ws"],
            subscriber=mentioning["hr"],
        )
        mention(mentioning, "handler", recorded=recorded)
        assert emailed(mentioning) == {mentioning["handler"].id}
        told = Notification.objects.filter(entity_identifier=mentioning["issue"].id, sender__contains="mentioned")
        assert set(told.values_list("receiver_id", flat=True)) == {mentioning["handler"].id}

    @pytest.mark.parametrize("recorded", [True, False])
    def test_with_no_subscriber_the_email_is_still_made(self, mentioning, recorded):
        mention(mentioning, "handler", recorded=recorded)
        assert emailed(mentioning) == {mentioning["handler"].id}

    def test_someone_who_takes_no_mention_emails_gets_none(self, mentioning):
        UserNotificationPreference.objects.filter(user=mentioning["handler"]).update(mention=False)
        mention(mentioning, "handler")
        assert emailed(mentioning) == set()
        assert Notification.objects.filter(receiver=mentioning["handler"], sender__contains="mentioned").exists()
