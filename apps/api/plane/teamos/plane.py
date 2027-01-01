# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Every use of Plane's own models, and of the few helpers we take from Plane, goes through this module.

When a Plane release renames or moves one of these, this file and its tests break, not every file of
ours that uses it. Users are referred to with settings.AUTH_USER_MODEL, as Plane's own models do.
"""

from plane.app.permissions import ROLE
from plane.authentication.utils.host import base_host as auth_base_host
from plane.authentication.adapter.credential import CredentialAdapter
from plane.authentication.adapter.error import AUTHENTICATION_ERROR_CODES, AuthenticationException
from plane.authentication.utils.login import user_login
from plane.authentication.utils.password import is_password_strong
from plane.authentication.utils.user_auth_workflow import post_user_auth_workflow
from plane.bgtasks.workspace_invitation_task import workspace_invitation
from plane.db.models import (
    APIToken,
    Cycle,
    CycleIssue,
    Estimate,
    EstimatePoint,
    FileAsset,
    Issue,
    IssueActivity,
    IssueAssignee,
    IssueComment,
    IssueLabel,
    IssueLink,
    IssueRelation,
    IssueSequence,
    IssueSubscriber,
    Label,
    Module,
    ModuleIssue,
    ModuleLink,
    ModuleMember,
    Page,
    Profile,
    Project,
    ProjectMember,
    ProjectPage,
    ProjectUserProperty,
    State,
    User,
    UserNotificationPreference,
    Webhook,
    Workspace,
    WorkspaceMember,
    WorkspaceMemberInvite,
)
from plane.db.models.session import SessionStore
from plane.license.models import Instance, InstanceAdmin, InstanceConfiguration
from plane.license.utils.encryption import decrypt_data, encrypt_data
from plane.license.utils.instance_value import get_configuration_value, get_email_configuration
from plane.settings.storage import S3Storage
from plane.utils.cache import invalidate_cache_directly
from plane.utils.content_validator import validate_html_content
from plane.utils.host import base_host
from plane.utils.exception_logger import log_exception
from plane.utils.path_validator import sanitize_filename
from plane.utils.url_security import pinned_fetch

__all__ = [
    "AUTHENTICATION_ERROR_CODES",
    "AuthenticationException",
    "CredentialAdapter",
    "Cycle",
    "CycleIssue",
    "Estimate",
    "EstimatePoint",
    "FileAsset",
    "Instance",
    "InstanceAdmin",
    "InstanceConfiguration",
    "Issue",
    "IssueActivity",
    "IssueAssignee",
    "IssueComment",
    "IssueLabel",
    "IssueLink",
    "IssueRelation",
    "IssueSequence",
    "IssueSubscriber",
    "Label",
    "Module",
    "ModuleIssue",
    "ModuleLink",
    "ModuleMember",
    "Page",
    "Profile",
    "Project",
    "ProjectMember",
    "ProjectPage",
    "ProjectUserProperty",
    "ROLE",
    "S3Storage",
    "SessionStore",
    "State",
    "User",
    "UserNotificationPreference",
    "Webhook",
    "Workspace",
    "WorkspaceMember",
    "WorkspaceMemberInvite",
    "add_comment",
    "add_project_member",
    "archive_work_item",
    "attach_file",
    "auth_base_host",
    "base_host",
    "create_project",
    "create_work_item",
    "decrypt_data",
    "encrypt_data",
    "get_configuration_value",
    "get_email_configuration",
    "invalidate_cache_directly",
    "is_password_strong",
    "log_exception",
    "pinned_fetch",
    "post_user_auth_workflow",
    "sanitize_filename",
    "update_work_item",
    "user_login",
    "validate_html_content",
    "workspace_invitation",
]


def after_commit(task, **kwargs):
    """Queue one of Plane's Celery tasks once the caller's transaction commits (at once outside one), as Plane's
    views do outside a transaction: a worker that ran first would read rows not committed yet, and drop the history
    or the notification. The arguments are taken now, so a task describes the work item as it was."""
    from django.db import transaction

    transaction.on_commit(lambda: task.delay(**kwargs))


def create_work_item(actor, project, data, origin=None):
    """A work item made as Plane's own create request makes it (IssueViewSet.create in
    app/views/issue/base.py): its serializer, then the activity, webhook and description-version tasks it
    queues, so Plane's history, notifications and webhooks see it as any other. data is what Plane's
    create request takes (name, description_html, state_id, priority, assignee_ids, label_ids, parent_id,
    start_date, target_date). No default assignee is added: a task without an owner waits in its queue.
    Plane's serializer and tasks are imported here, not at the top: Plane's views import TeamOS modules."""
    import json

    from crum import impersonate
    from django.core.serializers.json import DjangoJSONEncoder
    from django.utils import timezone

    from plane.app.serializers import IssueCreateSerializer
    from plane.bgtasks.issue_activities_task import issue_activity
    from plane.bgtasks.issue_description_version_task import issue_description_version_task
    from plane.bgtasks.webhook_task import model_activity

    serializer = IssueCreateSerializer(
        data=data,
        context={"project_id": project.id, "workspace_id": project.workspace_id, "default_assignee_id": None},
    )
    serializer.is_valid(raise_exception=True)
    # Plane's models take who made them from the request's user (crum); the system user has no request.
    with impersonate(actor):
        serializer.save()
    issue = serializer.instance
    requested = json.dumps(data, cls=DjangoJSONEncoder)
    after_commit(
        issue_activity,
        type="issue.activity.created",
        requested_data=requested,
        actor_id=str(actor.id),
        issue_id=str(issue.id),
        project_id=str(project.id),
        current_instance=None,
        epoch=int(timezone.now().timestamp()),
        notification=True,
        origin=origin,
    )
    after_commit(
        model_activity,
        model_name="issue",
        model_id=str(issue.id),
        requested_data=data,
        current_instance=None,
        actor_id=actor.id,
        slug=project.workspace.slug,
        origin=origin,
    )
    after_commit(
        issue_description_version_task,
        updated_issue=requested,
        issue_id=str(issue.id),
        user_id=actor.id,
        is_creating=True,
    )
    return issue


def create_project(actor, workspace, data):
    """A project made as Plane's own create request makes it (ProjectViewSet.create in app/views/project/base.py):
    its serializer, which also keeps the identifier, and the actor as its admin. The states are the caller's to
    make: Plane's view makes its default ones."""
    from crum import impersonate

    from plane.app.serializers import ProjectSerializer

    serializer = ProjectSerializer(data=data, context={"workspace_id": workspace.id})
    serializer.is_valid(raise_exception=True)
    with impersonate(actor):
        serializer.save()
    add_project_member(serializer.instance, actor, ROLE.ADMIN.value)
    return serializer.instance


def add_project_member(project, user, role):
    """A member of the project, as Plane's own add-members request makes one (ProjectMemberViewSet.create
    in app/views/project/member.py): a ProjectMember row, or the one they had made active again with the
    role, and the person's ProjectUserProperty, placed first in their sidebar. An active member keeps
    the role they have."""
    from django.db.models import Min

    member = ProjectMember.objects.filter(project=project, member=user).first()
    if member is not None:
        if not member.is_active:
            member.is_active, member.role = True, role
            member.save(update_fields=["is_active", "role"])
    else:
        # bulk_create, as Plane's view: ProjectMember.save() would add a second ProjectUserProperty for someone
        # who had one.
        ProjectMember.objects.bulk_create(
            [ProjectMember(project=project, member=user, role=role, workspace_id=project.workspace_id)]
        )
    if not ProjectUserProperty.objects.filter(project=project, user=user).exists():
        lowest = ProjectUserProperty.objects.filter(workspace_id=project.workspace_id, user=user).aggregate(
            lowest=Min("sort_order")
        )["lowest"]
        ProjectUserProperty.objects.create(
            project=project,
            user=user,
            workspace_id=project.workspace_id,
            sort_order=lowest - 10000 if lowest is not None else 65535,
        )
    return member


def update_work_item(actor, issue, data, origin=None):
    """A change of a work item as Plane's own update request makes it (IssueViewSet.partial_update): its
    current state as IssueDetailSerializer gives it (with the assignee, label and module ids Plane's view
    adds), the serializer, then the activity and webhook tasks, so Plane's history says who changed what."""
    import json

    from crum import impersonate
    from django.contrib.postgres.aggregates import ArrayAgg
    from django.contrib.postgres.fields import ArrayField
    from django.core.serializers.json import DjangoJSONEncoder
    from django.db.models import Q, UUIDField, Value
    from django.db.models.functions import Coalesce
    from django.utils import timezone

    from plane.app.serializers import IssueCreateSerializer, IssueDetailSerializer
    from plane.bgtasks.issue_activities_task import issue_activity
    from plane.bgtasks.webhook_task import model_activity
    from plane.utils.serializers import writable_data

    def ids(path, keep):
        return Coalesce(ArrayAgg(path, distinct=True, filter=keep), Value([], output_field=ArrayField(UUIDField())))

    current = (
        Issue.objects.filter(pk=issue.pk)
        .annotate(
            label_ids=ids("labels__id", ~Q(labels__id__isnull=True) & Q(label_issue__deleted_at__isnull=True)),
            assignee_ids=ids(
                "assignees__id",
                ~Q(assignees__id__isnull=True)
                & Q(assignees__member_project__is_active=True)
                & Q(issue_assignee__deleted_at__isnull=True),
            ),
            module_ids=ids(
                "issue_module__module_id",
                ~Q(issue_module__module_id__isnull=True)
                & Q(issue_module__module__archived_at__isnull=True)
                & Q(issue_module__deleted_at__isnull=True),
            ),
        )
        .first()
    )
    current_instance = json.dumps(IssueDetailSerializer(current).data, cls=DjangoJSONEncoder)
    serializer = IssueCreateSerializer(current, data=data, partial=True, context={"project_id": issue.project_id})
    serializer.is_valid(raise_exception=True)
    with impersonate(actor):
        serializer.save()
    accepted = writable_data(serializer, data)
    after_commit(
        issue_activity,
        type="issue.activity.updated",
        requested_data=json.dumps(accepted, cls=DjangoJSONEncoder),
        actor_id=str(actor.id),
        issue_id=str(issue.pk),
        project_id=str(issue.project_id),
        current_instance=current_instance,
        epoch=int(timezone.now().timestamp()),
        notification=True,
        origin=origin,
    )
    after_commit(
        model_activity,
        model_name="issue",
        model_id=str(issue.pk),
        requested_data=accepted,
        current_instance=current_instance,
        actor_id=actor.id,
        slug=issue.workspace.slug,
        origin=origin,
    )
    return serializer.instance


def assignee_ids_of(issue):
    """Who a work item is assigned to today: the users' ids, as text."""
    return {str(i) for i in IssueAssignee.objects.filter(issue=issue).values_list("assignee_id", flat=True)}


def others_changed_assignees(issue, actor):
    """Whether anyone but actor has changed who a work item is assigned to since it was made. Plane's history
    has a row for each such change (field "assignees"), written by its activity task just after the change."""
    return IssueActivity.objects.filter(issue=issue, field="assignees").exclude(actor=actor).exists()


def add_comment(actor, issue, comment_html, origin=None):
    """A comment as Plane's own comment request makes one (IssueCommentViewSet.create): the serializer, then
    the activity and webhook tasks, so it is in the work item's Activity and notifies its subscribers."""
    import json

    from crum import impersonate
    from django.core.serializers.json import DjangoJSONEncoder
    from django.utils import timezone

    from plane.app.serializers import IssueCommentSerializer
    from plane.bgtasks.issue_activities_task import issue_activity
    from plane.bgtasks.webhook_task import model_activity

    data = {"comment_html": comment_html}
    serializer = IssueCommentSerializer(data=data)
    serializer.is_valid(raise_exception=True)
    with impersonate(actor):
        serializer.save(project_id=issue.project_id, issue_id=issue.pk, actor=actor)
    after_commit(
        issue_activity,
        type="comment.activity.created",
        requested_data=json.dumps(serializer.data, cls=DjangoJSONEncoder),
        actor_id=str(actor.id),
        issue_id=str(issue.pk),
        project_id=str(issue.project_id),
        current_instance=None,
        epoch=int(timezone.now().timestamp()),
        notification=True,
        origin=origin,
    )
    after_commit(
        model_activity,
        model_name="issue_comment",
        model_id=str(serializer.data["id"]),
        requested_data=data,
        current_instance=None,
        actor_id=actor.id,
        slug=issue.workspace.slug,
        origin=origin,
    )
    return serializer.instance


def attach_file(actor, issue, stored, source, origin=None):
    """A file already in Plane's storage (intake_forms.store) attached to the work item, as the end of Plane's own
    upload does it (IssueAttachmentV2Endpoint): the FileAsset row, then the activity and metadata tasks. Returns
    (attachment, added): the one the work item has already when the same source sent the same content before."""
    import json

    from crum import impersonate
    from django.core.serializers.json import DjangoJSONEncoder
    from django.utils import timezone

    from plane.app.serializers import IssueAttachmentSerializer
    from plane.bgtasks.issue_activities_task import issue_activity
    from plane.bgtasks.storage_metadata_task import get_asset_object_metadata

    kind = FileAsset.EntityTypeContext.ISSUE_ATTACHMENT
    before = FileAsset.objects.filter(
        issue=issue, entity_type=kind, external_source=source, external_id=stored["digest"], is_deleted=False
    ).first()
    if before is not None:
        return before, False
    with impersonate(actor):
        asset = FileAsset.objects.create(
            attributes={"name": stored["name"], "type": stored["type"], "size": stored["size"]},
            asset=stored["key"],
            size=stored["size"],
            workspace_id=issue.workspace_id,
            project_id=issue.project_id,
            issue=issue,
            created_by=actor,
            entity_type=kind,
            external_source=source,
            external_id=stored["digest"],
            is_uploaded=True,
        )
    after_commit(
        issue_activity,
        type="attachment.activity.created",
        requested_data=None,
        actor_id=str(actor.id),
        issue_id=str(issue.id),
        project_id=str(issue.project_id),
        current_instance=json.dumps(IssueAttachmentSerializer(asset).data, cls=DjangoJSONEncoder),
        epoch=int(timezone.now().timestamp()),
        notification=True,
        origin=origin,
    )
    after_commit(get_asset_object_metadata, asset_id=str(asset.id))
    return asset, True


def archive_work_item(actor, issue, origin=None, automation=False):
    """A closed work item archived as Plane's own "Archive" does it (IssueArchiveViewSet.archive): the activity
    task first, with the work item as it was, then archived_at set to today. automation: Plane's history says
    "Plane has archived the issue", as for its own automatic archiving, instead of the actor's archive."""
    import json

    from crum import impersonate
    from django.core.serializers.json import DjangoJSONEncoder
    from django.utils import timezone

    from plane.app.serializers import IssueSerializer
    from plane.bgtasks.issue_activities_task import issue_activity

    today = timezone.now().date()
    after_commit(
        issue_activity,
        type="issue.activity.updated",
        requested_data=json.dumps({"archived_at": str(today), "automation": automation}),
        actor_id=str(actor.id),
        issue_id=str(issue.id),
        project_id=str(issue.project_id),
        current_instance=json.dumps(IssueSerializer(issue).data, cls=DjangoJSONEncoder),
        epoch=int(timezone.now().timestamp()),
        notification=True,
        origin=origin,
    )
    issue.archived_at = today
    with impersonate(actor):
        issue.save()
    return issue
