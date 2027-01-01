# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Runs of the Linear import started from a project's settings (linear_runs.py, ADR 0029)."""

from django.conf import settings
from django.db import models
from django.db.models import F, Q

from ..plane import Project
from .base import PLANE, WorkspaceModel, one_of


class LinearRunStatus(models.TextChoices):
    QUEUED = "queued"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"


ACTIVE = (LinearRunStatus.QUEUED, LinearRunStatus.RUNNING)


class LinearRun(WorkspaceModel):
    """One import, or one preview of it (a run that keeps nothing), of a Linear team into a project. key is the
    Linear API key, encrypted, held only while the run waits and works: it is emptied when the run ends, however
    it ends. result is what was added and changed, with the notes for a person; error, why it failed."""

    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name=PLANE)
    status = models.CharField(max_length=10, default=LinearRunStatus.QUEUED)
    preview = models.BooleanField(default=False)
    overwrite = models.BooleanField(default=False)
    team_id = models.CharField(max_length=64)
    team_key = models.CharField(max_length=20, blank=True, default="")
    team_name = models.CharField(max_length=255, blank=True, default="")
    key = models.TextField(null=True, blank=True)
    stage = models.CharField(max_length=100, blank=True, default="")
    result = models.JSONField(default=dict)
    error = models.TextField(null=True, blank=True)
    started_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name=PLANE
    )
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "teamos_linear_run"
        constraints = [
            one_of("status", LinearRunStatus, "teamos_linear_run_status_check"),
            models.UniqueConstraint(
                F("project"),
                condition=Q(status__in=ACTIVE),
                name="teamos_linear_run_one_active",
                violation_error_message="An import from Linear is running in this project already.",
            ),
        ]
        indexes = [models.Index(F("project"), F("created_at").desc(), name="teamos_linear_run_at_idx")]
