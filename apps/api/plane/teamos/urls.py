# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""The TeamOS API, served under /api/teamos/ (plane/urls.py includes it)."""

from django.urls import path, re_path

from .people import Chart, PeopleInvite, PeopleList, PersonDetail, PersonLine, PlannedMove
from .designations import Designations, MemberDesignation
from .intake_templates import IntakeTemplateDetail, IntakeTemplateList
from .task_types import TaskTypeDetail, TaskTypeList
from .tasks_project import TasksProjectEndpoint
from .admin import AdminSetup
from .calendar_days import CalendarDates
from .setup_file import DashboardFile, DashboardsFile, GoalsFile, HooksFile, OrgFile, StatesFile, TemplatesFile
from .dashboards import DashboardData, DashboardDetail, DashboardList, WidgetData, WidgetDetail, WidgetItems, WidgetList
from .intake_hooks import HookDeliveries, HookDelivery, HookDeliveryDetail, HookDetail, HookList, HookSecret
from .intake_csv import TableRows, TableSetup
from .intake_pull import HookPull
from .linear_runs import LinearImportState, LinearTeams, LinearUntie
from .notify import NotificationPrefs, Notifications, NotificationsRead
from .task_rules import RunRules
from . import task_notices  # noqa: F401  (its jobs join "Run the rules now" in this process too)
from .work_tasks import TaskList
from .work_item_templates import TemplateDetail, TemplateList
from .views import (
    AuditEndpoint,
    InstanceAdminsEndpoint,
    InviteLinkDetail,
    InviteLinkJoin,
    InviteLinkSetUp,
    MemberReactivate,
    InvitationList,
    InvitationResend,
    MyAccessEndpoint,
    NoSuchEndpoint,
    SettingsEndpoint,
    TeamosEndpoint,
    WorkItemFieldsEndpoint,
)
from .instance import CompanyChoices, InstanceDepartments, InstanceLevels, InstancePeople, InstanceRoles, WorkspaceLimit
from .two_factor_views import InstanceSecondStep, InstanceTwoFactor, MyTwoFactor, SecondStepView
from .structure import (
    DepartmentDetail,
    DepartmentList,
    DepartmentMerge,
    DepartmentSplit,
    LevelDetail,
    LevelLadder,
    LevelList,
    LevelOrder,
    RoleDetail,
    RoleList,
    StructureRead,
    StructureTree,
)
from .table_columns import TableColumnList, TableColumnValues
from .goals import GoalDetail, Goals, GoalStatusView, WorkItemGoal
from .kpis import (
    KpiGoalDetail,
    KpiGoals,
    KpiGroupDetail,
    KpiGroups,
    KpiItemArchive,
    KpiItemDetail,
    KpiItemRestore,
    KpiItems,
    KpiLibrary,
    KpiMeasureFields,
    KpiMeasurePreview,
    KpiPersonScores,
    KpiPersonWorkItems,
    KpiCopy,
    KpiRoleForm,
)

urlpatterns = [
    path("", TeamosEndpoint.as_view(), name="teamos"),
    # The link in an invitation email (invite_links.py): open to anyone, the token being the proof. The token is
    # sent in the JSON body, never in the address, which access logs and Plane's request log write (ADR 0022).
    path("invite/", InviteLinkDetail.as_view(), name="teamos-invite-link"),
    path("invite/set-up/", InviteLinkSetUp.as_view(), name="teamos-invite-link-set-up"),
    path("invite/join/", InviteLinkJoin.as_view(), name="teamos-invite-link-join"),
    # Two-factor sign-in (two_factor.py, ADR 0028)
    path("second-step/", SecondStepView.as_view(), name="teamos-second-step"),
    path("two-factor/", MyTwoFactor.as_view(), name="teamos-two-factor"),
    path("instances/second-step/", InstanceSecondStep.as_view(), name="teamos-instance-second-step"),
    path("instances/two-factor/", InstanceTwoFactor.as_view(), name="teamos-instance-two-factor"),
    # God mode (instance.py): Plane reads God mode's session for an address with "instances" in it
    path("instances/company-choices/", CompanyChoices.as_view(), name="teamos-company-choices"),
    path("instances/workspace-limit/", WorkspaceLimit.as_view(), name="teamos-workspace-limit"),
    path("instances/people/", InstancePeople.as_view(), name="teamos-instance-people"),
    path("instances/structure/departments/", InstanceDepartments.as_view(), name="teamos-instance-departments"),
    path("instances/structure/levels/", InstanceLevels.as_view(), name="teamos-instance-levels"),
    path("instances/structure/roles/", InstanceRoles.as_view(), name="teamos-instance-roles"),
    path("workspaces/<str:slug>/me/", MyAccessEndpoint.as_view(), name="teamos-me"),
    path("workspaces/<str:slug>/audit/", AuditEndpoint.as_view(), name="teamos-audit"),
    # The workspace's own settings, each change audited (workspace_settings.py).
    path("workspaces/<str:slug>/settings/", SettingsEndpoint.as_view(), name="teamos-settings"),
    # Plane's Members settings: whose place is locked and reactivating (members.py), when each invitation expires and
    # "Resend invite" (invitations.py).
    path("workspaces/<str:slug>/instance-admins/", InstanceAdminsEndpoint.as_view(), name="teamos-instance-admins"),
    path(
        "workspaces/<str:slug>/members/<uuid:user_id>/reactivate/",
        MemberReactivate.as_view(),
        name="teamos-member-reactivate",
    ),
    path("workspaces/<str:slug>/invitations/", InvitationList.as_view(), name="teamos-invitations"),
    path(
        "workspaces/<str:slug>/invitations/<uuid:invitation_id>/resend/",
        InvitationResend.as_view(),
        name="teamos-invitation-resend",
    ),
    # Structure: levels, departments, roles and their settings (structure.py).
    path("workspaces/<str:slug>/structure/", StructureRead.as_view(), name="teamos-structure"),
    path("workspaces/<str:slug>/structure/tree/", StructureTree.as_view(), name="teamos-structure-tree"),
    path("workspaces/<str:slug>/structure/levels/", LevelList.as_view(), name="teamos-levels"),
    path("workspaces/<str:slug>/structure/levels/order/", LevelOrder.as_view(), name="teamos-level-order"),
    path("workspaces/<str:slug>/structure/levels/ladder/", LevelLadder.as_view(), name="teamos-level-ladder"),
    path("workspaces/<str:slug>/structure/levels/<uuid:level_id>/", LevelDetail.as_view(), name="teamos-level"),
    path("workspaces/<str:slug>/structure/departments/", DepartmentList.as_view(), name="teamos-departments"),
    path(
        "workspaces/<str:slug>/structure/departments/<uuid:department_id>/",
        DepartmentDetail.as_view(),
        name="teamos-department",
    ),
    path(
        "workspaces/<str:slug>/structure/departments/<uuid:department_id>/merge/",
        DepartmentMerge.as_view(),
        name="teamos-department-merge",
    ),
    path(
        "workspaces/<str:slug>/structure/departments/<uuid:department_id>/split/",
        DepartmentSplit.as_view(),
        name="teamos-department-split",
    ),
    path("workspaces/<str:slug>/structure/roles/", RoleList.as_view(), name="teamos-roles"),
    path("workspaces/<str:slug>/structure/roles/<uuid:role_id>/", RoleDetail.as_view(), name="teamos-role"),
    # Work item templates of a project (work_item_templates.py)
    path(
        "workspaces/<str:slug>/projects/<uuid:project_id>/templates/",
        TemplateList.as_view(),
        name="teamos-templates",
    ),
    path(
        "workspaces/<str:slug>/projects/<uuid:project_id>/templates/<uuid:template_id>/",
        TemplateDetail.as_view(),
        name="teamos-template",
    ),
    # Inbound webhooks (intake_hooks.py): a project's hooks, their delivery log, and the address another system
    # delivers to
    # A page's Export and Import (setup_file.py)
    path("workspaces/<str:slug>/structure/file/", OrgFile.as_view(), name="teamos-structure-file"),
    path("workspaces/<str:slug>/kpis/file/", GoalsFile.as_view(), name="teamos-kpis-file"),
    path(
        "workspaces/<str:slug>/projects/<uuid:project_id>/states/file/",
        StatesFile.as_view(),
        name="teamos-states-file",
    ),
    path(
        "workspaces/<str:slug>/projects/<uuid:project_id>/templates/file/",
        TemplatesFile.as_view(),
        name="teamos-templates-file",
    ),
    path(
        "workspaces/<str:slug>/projects/<uuid:project_id>/hooks/file/",
        HooksFile.as_view(),
        name="teamos-hooks-file",
    ),
    path("workspaces/<str:slug>/dashboards/file/", DashboardsFile.as_view(), name="teamos-dashboards-file"),
    path(
        "workspaces/<str:slug>/dashboards/<uuid:dashboard_id>/file/",
        DashboardFile.as_view(),
        name="teamos-dashboard-file",
    ),
    path("workspaces/<str:slug>/projects/<uuid:project_id>/hooks/", HookList.as_view(), name="teamos-hooks"),
    path(
        "workspaces/<str:slug>/projects/<uuid:project_id>/hooks/<uuid:hook_id>/",
        HookDetail.as_view(),
        name="teamos-hook",
    ),
    path(
        "workspaces/<str:slug>/projects/<uuid:project_id>/hooks/<uuid:hook_id>/secret/",
        HookSecret.as_view(),
        name="teamos-hook-secret",
    ),
    path(
        "workspaces/<str:slug>/projects/<uuid:project_id>/hooks/<uuid:hook_id>/pull/",
        HookPull.as_view(),
        name="teamos-hook-pull",
    ),
    # A table from a file (intake_csv.py): how a CSV reads and what it needs made, then its rows through a hook
    path(
        "workspaces/<str:slug>/projects/<uuid:project_id>/hooks/csv/",
        TableSetup.as_view(),
        name="teamos-hook-table",
    ),
    path(
        "workspaces/<str:slug>/projects/<uuid:project_id>/hooks/<uuid:hook_id>/csv/",
        TableRows.as_view(),
        name="teamos-hook-table-rows",
    ),
    path(
        "workspaces/<str:slug>/projects/<uuid:project_id>/hooks/<uuid:hook_id>/deliveries/",
        HookDeliveries.as_view(),
        name="teamos-hook-deliveries",
    ),
    path(
        "workspaces/<str:slug>/projects/<uuid:project_id>/hooks/<uuid:hook_id>/deliveries/<uuid:delivery_id>/",
        HookDeliveryDetail.as_view(),
        name="teamos-hook-delivery-detail",
    ),
    path("hooks/<uuid:hook_id>/", HookDelivery.as_view(), name="teamos-hook-delivery"),
    # The Linear import of a project's settings (linear_runs.py).
    path(
        "workspaces/<str:slug>/projects/<uuid:project_id>/linear/",
        LinearImportState.as_view(),
        name="teamos-linear",
    ),
    path(
        "workspaces/<str:slug>/projects/<uuid:project_id>/linear/teams/",
        LinearTeams.as_view(),
        name="teamos-linear-teams",
    ),
    path(
        "workspaces/<str:slug>/projects/<uuid:project_id>/linear/untie/",
        LinearUntie.as_view(),
        name="teamos-linear-untie",
    ),
    # A work item's template fields (work_items.py)
    path(
        "workspaces/<str:slug>/projects/<uuid:project_id>/work-items/<uuid:issue_id>/fields/",
        WorkItemFieldsEndpoint.as_view(),
        name="teamos-work-item-fields",
    ),
    # The template fields as columns of the table of work items (table_columns.py)
    path(
        "workspaces/<str:slug>/projects/<uuid:project_id>/table-columns/",
        TableColumnList.as_view(),
        name="teamos-table-columns",
    ),
    path(
        "workspaces/<str:slug>/projects/<uuid:project_id>/table-columns/values/",
        TableColumnValues.as_view(),
        name="teamos-table-column-values",
    ),
    # The dates Plane's calendar can show the work items by, and a card moved to another day (calendar_days.py)
    path(
        "workspaces/<str:slug>/projects/<uuid:project_id>/calendar-dates/",
        CalendarDates.as_view(),
        name="teamos-calendar-dates",
    ),
    # The company's goals and the work items linked to them (goals.py)
    path("workspaces/<str:slug>/goals/", Goals.as_view(), name="teamos-goals"),
    path("workspaces/<str:slug>/goals/<uuid:goal_id>/", GoalDetail.as_view(), name="teamos-goal"),
    path("workspaces/<str:slug>/goals/<uuid:goal_id>/status/", GoalStatusView.as_view(), name="teamos-goal-status"),
    path(
        "workspaces/<str:slug>/projects/<uuid:project_id>/work-items/<uuid:issue_id>/goal/",
        WorkItemGoal.as_view(),
        name="teamos-work-item-goal",
    ),
    # Goals marked each quarter (kpis.py)
    path("workspaces/<str:slug>/kpis/", KpiLibrary.as_view(), name="teamos-kpis"),
    path("workspaces/<str:slug>/kpis/goals/", KpiGoals.as_view(), name="teamos-kpi-goals"),
    path("workspaces/<str:slug>/kpis/goals/<uuid:goal_id>/", KpiGoalDetail.as_view(), name="teamos-kpi-goal"),
    path("workspaces/<str:slug>/kpis/groups/", KpiGroups.as_view(), name="teamos-kpi-groups"),
    path("workspaces/<str:slug>/kpis/groups/<uuid:group_id>/", KpiGroupDetail.as_view(), name="teamos-kpi-group"),
    path("workspaces/<str:slug>/kpis/items/", KpiItems.as_view(), name="teamos-kpi-items"),
    path("workspaces/<str:slug>/kpis/items/<uuid:kpi_id>/", KpiItemDetail.as_view(), name="teamos-kpi-item"),
    path(
        "workspaces/<str:slug>/kpis/items/<uuid:kpi_id>/archive/",
        KpiItemArchive.as_view(),
        name="teamos-kpi-item-archive",
    ),
    path(
        "workspaces/<str:slug>/kpis/items/<uuid:kpi_id>/restore/",
        KpiItemRestore.as_view(),
        name="teamos-kpi-item-restore",
    ),
    path("workspaces/<str:slug>/kpis/roles/<uuid:role_id>/", KpiRoleForm.as_view(), name="teamos-kpi-role"),
    path("workspaces/<str:slug>/kpis/copy/", KpiCopy.as_view(), name="teamos-kpi-copy"),
    path("workspaces/<str:slug>/kpis/measure-fields/", KpiMeasureFields.as_view(), name="teamos-kpi-measure-fields"),
    path("workspaces/<str:slug>/kpis/measure-preview/", KpiMeasurePreview.as_view(), name="teamos-kpi-measure-preview"),
    path(
        "workspaces/<str:slug>/kpis/people/<uuid:person_id>/work-items/",
        KpiPersonWorkItems.as_view(),
        name="teamos-kpi-person-work-items",
    ),
    path(
        "workspaces/<str:slug>/kpis/people/<uuid:person_id>/scores/",
        KpiPersonScores.as_view(),
        name="teamos-kpi-scores",
    ),
    # Task types and intake templates (task_types.py, intake_templates.py)
    path("workspaces/<str:slug>/task-types/", TaskTypeList.as_view(), name="teamos-task-types"),
    path("workspaces/<str:slug>/task-types/<uuid:type_id>/", TaskTypeDetail.as_view(), name="teamos-task-type"),
    path("workspaces/<str:slug>/intake-templates/", IntakeTemplateList.as_view(), name="teamos-intake-templates"),
    path(
        "workspaces/<str:slug>/intake-templates/<uuid:template_id>/",
        IntakeTemplateDetail.as_view(),
        name="teamos-intake-template",
    ),
    # The Tasks project and its tasks (tasks_project.py, work_tasks.py)
    path("workspaces/<str:slug>/tasks/project/", TasksProjectEndpoint.as_view(), name="teamos-tasks-project"),
    path("workspaces/<str:slug>/tasks/", TaskList.as_view(), name="teamos-tasks"),
    # The task rules, now (task_rules.py)
    path("workspaces/<str:slug>/rules/run/", RunRules.as_view(), name="teamos-rules-run"),
    path("workspaces/<str:slug>/admin/setup/", AdminSetup.as_view(), name="teamos-admin-setup"),
    # The inbox (notify.py)
    path("workspaces/<str:slug>/notifications/", Notifications.as_view(), name="teamos-notifications"),
    path("workspaces/<str:slug>/notifications/read/", NotificationsRead.as_view(), name="teamos-notifications-read"),
    path("workspaces/<str:slug>/notifications/prefs/", NotificationPrefs.as_view(), name="teamos-notification-prefs"),
    path("workspaces/<str:slug>/dashboards/", DashboardList.as_view(), name="teamos-dashboards"),
    path("workspaces/<str:slug>/dashboards/<uuid:dashboard_id>/", DashboardDetail.as_view(), name="teamos-dashboard"),
    path(
        "workspaces/<str:slug>/dashboards/<uuid:dashboard_id>/data/",
        DashboardData.as_view(),
        name="teamos-dashboard-data",
    ),
    path(
        "workspaces/<str:slug>/dashboards/<uuid:dashboard_id>/widgets/",
        WidgetList.as_view(),
        name="teamos-dashboard-widgets",
    ),
    path(
        "workspaces/<str:slug>/dashboards/<uuid:dashboard_id>/widgets/<uuid:widget_id>/",
        WidgetDetail.as_view(),
        name="teamos-dashboard-widget",
    ),
    path(
        "workspaces/<str:slug>/dashboards/<uuid:dashboard_id>/widgets/<uuid:widget_id>/data/",
        WidgetData.as_view(),
        name="teamos-dashboard-widget-data",
    ),
    path(
        "workspaces/<str:slug>/dashboards/<uuid:dashboard_id>/widgets/<uuid:widget_id>/items/",
        WidgetItems.as_view(),
        name="teamos-dashboard-widget-items",
    ),
    # People (people.py)
    path("workspaces/<str:slug>/chart/", Chart.as_view(), name="teamos-chart"),
    # Designations on the Members page (designations.py)
    path("workspaces/<str:slug>/designations/", Designations.as_view(), name="teamos-designations"),
    path(
        "workspaces/<str:slug>/designations/members/<uuid:user_id>/",
        MemberDesignation.as_view(),
        name="teamos-member-designation",
    ),
    path("workspaces/<str:slug>/people/", PeopleList.as_view(), name="teamos-people"),
    path("workspaces/<str:slug>/people/invite/", PeopleInvite.as_view(), name="teamos-people-invite"),
    path("workspaces/<str:slug>/people/<uuid:person_id>/", PersonDetail.as_view(), name="teamos-person"),
    path("workspaces/<str:slug>/people/<uuid:person_id>/line/", PersonLine.as_view(), name="teamos-person-line"),
    path(
        "workspaces/<str:slug>/people/<uuid:person_id>/planned-move/",
        PlannedMove.as_view(),
        name="teamos-person-planned-move",
    ),
    # Last: any other address under /api/teamos/ gets a 404 in TeamOS's error shape.
    re_path(r"^.*$", NoSuchEndpoint.as_view(), name="teamos-no-such-endpoint"),
]
