# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Goals in three levels (kpis.py, ADR 0032): the company's goals, the department goals under each (the groups),
the individual goals under those (the KPIs), the individual goals of each role with their weights, and each
person's mark of each one in a quarter: not met, met or exceeded."""

from django.conf import settings
from django.db import models
from django.db.models import F, Q
from django.db.models.functions import Lower

from ..plane import Issue, Project
from .base import PLANE, WorkspaceModel, one_of
from .org import Department, Person, Role

# A mark of an individual goal, as points: not met, met, exceeded.
NOT_MET, MET, EXCEEDED = 0, 1, 2


def unique_name(table, *scope):
    return models.UniqueConstraint(
        *(F(field) for field in scope),
        Lower("name"),
        condition=Q(retired_at__isnull=True),
        name=f"teamos_{table}_name_unique",
        violation_error_message="This name is taken already.",
    )


class GoalStatus(models.TextChoices):
    OPEN = "open"
    ACHIEVED = "achieved"
    MISSED = "missed"


class KpiGoal(WorkspaceModel):
    """A goal of the company (goals.py, ADR 0031): department goals are under it and work items are linked
    to it. Its status is set by hand: the work items show how far it is, a person says whether it was achieved."""

    name = models.CharField(max_length=255)
    description = models.TextField(blank=True, default="")
    target_date = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=10, choices=GoalStatus.choices, default=GoalStatus.OPEN)
    status_note = models.TextField(blank=True, default="")
    status_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name=PLANE
    )
    status_at = models.DateTimeField(null=True, blank=True)
    retired_at = models.DateTimeField(null=True, blank=True)

    @classmethod
    def one(cls, workspace, goal_id):
        """The company goal of this id in the workspace, or None when it is not there or was removed."""
        return cls.objects.filter(workspace=workspace, id=goal_id, retired_at__isnull=True).first()

    class Meta:
        db_table = "teamos_kpi_goal"
        constraints = [
            unique_name("kpi_goal", "workspace"),
            one_of("status", GoalStatus, "teamos_kpi_goal_status_valid"),
        ]


class GoalWorkItem(WorkspaceModel):
    """A work item of Plane's linked to a goal: at most one goal a work item."""

    goal = models.ForeignKey(KpiGoal, on_delete=models.CASCADE, related_name="work_items")
    issue = models.ForeignKey(Issue, on_delete=models.CASCADE, related_name=PLANE)
    linked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name=PLANE
    )

    class Meta:
        db_table = "teamos_goal_work_item"
        constraints = [
            models.UniqueConstraint(
                fields=["issue"],
                name="teamos_goal_work_item_unique",
                violation_error_message="This work item is linked to a goal already.",
            )
        ]
        indexes = [models.Index(fields=["goal"], name="teamos_goal_work_item_goal_idx")]


class KpiGroup(WorkspaceModel):
    """A department goal: a named set of individual goals under one company goal, for the departments named on it
    (KpiGroupDepartment), or for every department when none is."""

    name = models.CharField(max_length=255)
    goal = models.ForeignKey(KpiGoal, on_delete=models.RESTRICT, related_name="groups")
    retired_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "teamos_kpi_group"
        constraints = [unique_name("kpi_group", "workspace")]


class KpiGroupDepartment(WorkspaceModel):
    """A department a department goal is for. A department goal with none is common: every department's."""

    group = models.ForeignKey(KpiGroup, on_delete=models.CASCADE, related_name="departments")
    department = models.ForeignKey(Department, on_delete=models.CASCADE, related_name="+")

    class Meta:
        db_table = "teamos_kpi_group_department"
        constraints = [
            models.UniqueConstraint(
                fields=["group", "department"],
                name="teamos_kpi_group_department_unique",
                violation_error_message="This department goal is for this department already.",
            )
        ]


class Kpi(WorkspaceModel):
    """An individual goal of one role, under a department goal: what is expected and the target, in the company's
    words. It is marked by hand, or from the work items of one project (measure, kpi_measures.py). It is never
    shared between roles (ADR 0033): two roles with the same goal each have their own. One that is archived
    (retired_at) is off its role's form until it is restored.

    It is a goal of one quarter (year, quarter; ADR 0040): every quarter has its own goals, and a goal that goes on
    into the next quarter is copied there, so a past quarter keeps its goals as they were."""

    group = models.ForeignKey(KpiGroup, on_delete=models.RESTRICT, related_name="kpis")
    # The role it is a goal of; none: one made before goals had a role, that was on no role's form.
    role = models.ForeignKey(Role, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    # A goal of one person only (ADR 0035), with its weight beside the weights of the person's role; it has no
    # role, and follows the person when their role changes.
    person = models.ForeignKey(Person, on_delete=models.CASCADE, null=True, blank=True, related_name="+")
    weight = models.PositiveSmallIntegerField(null=True, blank=True)
    name = models.CharField(max_length=255)
    description = models.TextField(blank=True, default="")
    target = models.CharField(max_length=255, blank=True, default="")
    # The project whose work items mark it, and how they are counted; neither: marked by hand.
    project = models.ForeignKey(Project, on_delete=models.SET_NULL, null=True, blank=True, related_name=PLANE)
    measure = models.JSONField(null=True, blank=True)
    year = models.PositiveSmallIntegerField()
    quarter = models.PositiveSmallIntegerField()
    retired_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "teamos_kpi"
        constraints = [
            # A role has one goal of a name in a quarter.
            unique_name("kpi", "role", "year", "quarter"),
            # A person has one goal of a name in a quarter, among those that are theirs alone.
            models.UniqueConstraint(
                F("person"),
                F("year"),
                F("quarter"),
                Lower("name"),
                condition=Q(retired_at__isnull=True, person__isnull=False),
                name="teamos_kpi_person_name_unique",
                violation_error_message="This person has a goal of this name already.",
            ),
            models.CheckConstraint(
                condition=Q(person__isnull=True)
                | Q(role__isnull=True, weight__isnull=False, weight__gte=1, weight__lte=100),
                name="teamos_kpi_person_weight",
                violation_error_message="A goal of one person has no role, and a weight from 1 to 100 percent.",
            ),
            models.CheckConstraint(
                condition=Q(quarter__gte=1, quarter__lte=4),
                name="teamos_kpi_quarter_range",
                violation_error_message="A quarter is 1, 2, 3 or 4.",
            ),
        ]
        indexes = [models.Index(fields=["workspace", "year", "quarter"], name="teamos_kpi_quarter_idx")]


class RoleKpi(WorkspaceModel):
    """An individual goal on its role's form, with its weight in percent. The weights of a role's form total 100
    (kpis.py). A goal is on one form: its own role's."""

    role = models.ForeignKey(Role, on_delete=models.CASCADE, related_name="+")
    kpi = models.ForeignKey(Kpi, on_delete=models.CASCADE, related_name="roles")
    weight = models.PositiveSmallIntegerField()
    position = models.PositiveSmallIntegerField(default=0)

    class Meta:
        db_table = "teamos_kpi_role"
        constraints = [
            models.UniqueConstraint(
                fields=["kpi"],
                name="teamos_kpi_role_one_role",
                violation_error_message="This goal is on another role's form already.",
            ),
            models.CheckConstraint(
                condition=Q(weight__gte=1, weight__lte=100),
                name="teamos_kpi_role_weight_range",
                violation_error_message="A weight is from 1 to 100 percent.",
            ),
        ]


class KpiScore(WorkspaceModel):
    """What a line manager or an admin gave a person for one individual goal in one quarter: not met, met or
    exceeded, with what the person did. A goal measured from work items has no row: its mark is counted when it is
    read."""

    person = models.ForeignKey(Person, on_delete=models.CASCADE, related_name="+")
    kpi = models.ForeignKey(Kpi, on_delete=models.CASCADE, related_name="scores")
    year = models.PositiveSmallIntegerField()
    quarter = models.PositiveSmallIntegerField()
    mark = models.PositiveSmallIntegerField(default=MET)
    note = models.TextField(blank=True, default="")
    scored_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name=PLANE
    )

    class Meta:
        db_table = "teamos_kpi_score"
        constraints = [
            models.UniqueConstraint(
                fields=["person", "kpi", "year", "quarter"],
                name="teamos_kpi_score_unique",
                violation_error_message="This person has a mark for this goal in this quarter already.",
            ),
            models.CheckConstraint(
                condition=Q(quarter__gte=1, quarter__lte=4),
                name="teamos_kpi_score_quarter_range",
                violation_error_message="A quarter is 1, 2, 3 or 4.",
            ),
            models.CheckConstraint(
                condition=Q(mark__lte=EXCEEDED),
                name="teamos_kpi_score_mark_range",
                violation_error_message="A mark is not met, met or exceeded.",
            ),
        ]
        indexes = [models.Index(fields=["workspace", "year", "quarter"], name="teamos_kpi_score_quarter_idx")]
