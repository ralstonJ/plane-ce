# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""The Linear import from a project's settings (ADR 0029): an admin of the project gives a Linear API key, picks a
team, and its issues, cycles, projects and the rest come into the project (linear_import.py), in Plane's worker.

A run is a row (models/linear.py). A preview is a run that keeps nothing: the same reading and writing, rolled back,
so what it says would come is what comes. One run at a time for a project. The key is kept encrypted only while a
run waits and works, is emptied when the run ends, and is in no answer, log or audit row; a run that never ended
(the worker stopped) is failed after STALE, by the page or the scheduled job, which empties its key too.

The first import ties the project to the team (linear_import.why_not). An admin unties them on the same page (untie):
what the import made stays, and the team can then come into another project, or another team into this one.
"""

import datetime

from django.db import transaction
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response

from . import work_item_templates, work_items
from .errors import TeamosError, describe
from .intake_sources import sealed, unsealed
from .jobs import job
from .linear import READS, TEAM, TEAMS, Linear, LinearError, read_team
from .linear_import import SOURCE, Import, why_not
from .models import LinearRun, LinearRunStatus
from .models.linear import ACTIVE
from .plane import Issue, Project, log_exception
from .structure import invalid
from .views import WorkspaceEndpoint

STALE = datetime.timedelta(hours=2)  # a run still waiting or working after this did not end by itself
KEPT = 20  # runs of a project that are kept
NOTES = 200  # notes of a run that are kept
KEY_LIMIT = 500
STOPPED = "The import did not finish: the worker that ran it stopped. Start it again."
FILE_NOTE = 'The file "'  # a preview fetches no files, so it has nothing to say of them


def require_admin(access, project):
    """As for hooks and templates: an admin of the project, or of the workspace."""
    if not work_item_templates.can_edit(access, project):
        raise TeamosError(
            f"Only an admin of the {project.name} project, or of the workspace, imports into it from Linear.",
            code="not_allowed",
            status=403,
        )


def refused(problem):
    return TeamosError(str(problem), code="linear", status=400)


# ---- what the page reads ----------------------------------------------------------------------------
def expire(runs):
    """Fail the runs that never ended, and empty their keys."""
    return runs.filter(status__in=ACTIVE, created_at__lt=timezone.now() - STALE).update(
        status=LinearRunStatus.FAILED, error=STOPPED, key=None, stage="", finished_at=timezone.now()
    )


@job("expire linear imports")
def expire_all(workspace, today):
    return expire(LinearRun.objects.filter(workspace=workspace))


def name_of(user):
    if user is None:
        return None
    return user.display_name or " ".join(part for part in (user.first_name, user.last_name) if part) or user.email


def run_dict(run):
    return {
        "id": run.id,
        "status": run.status,
        "preview": run.preview,
        "overwrite": run.overwrite,
        "team": {"id": run.team_id, "key": run.team_key, "name": run.team_name},
        "stage": run.stage,
        "result": run.result or None,
        "error": run.error,
        "started_by": name_of(run.started_by),
        "created_at": run.created_at,
        "finished_at": run.finished_at,
    }


def runs_of(project):
    return LinearRun.objects.filter(project=project).select_related("started_by").order_by("-created_at")


def team_of(project, runs):
    """The Linear team the project is tied to, or None, named as its latest run named it: a team the command
    brought has no run here, so no name."""
    if project.external_source != SOURCE or not project.external_id:
        return None
    last = next((run for run in runs if run.team_id == project.external_id), None)
    return {"id": project.external_id, "key": last.team_key if last else "", "name": last.team_name if last else ""}


def state(access, project_id):
    project = work_items.project_of(access, project_id)
    require_admin(access, project)
    expire(LinearRun.objects.filter(project=project))
    runs = list(runs_of(project)[:KEPT])
    return {
        "project": {"id": project.id, "name": project.name, "identifier": project.identifier},
        # The team the project is tied to by its first import; other_import: it holds an import from elsewhere.
        "team": team_of(project, runs),
        "other_import": bool(project.external_source) and project.external_source != SOURCE,
        "work_items": Issue.objects.filter(project=project).count(),
        "active": next((run_dict(run) for run in runs if run.status in ACTIVE), None),
        "runs": [run_dict(run) for run in runs if run.status not in ACTIVE],
    }


# ---- what the page asks ------------------------------------------------------------------------------
def key_given(body):
    if not isinstance(body, dict):
        raise invalid(None, "Send it as a JSON object.")
    key = body.get("key")
    if not isinstance(key, str) or not key.strip():
        raise invalid("key", "Linear API key: paste the key made in Linear (Settings, Security & access).")
    if len(key.strip()) > KEY_LIMIT:
        raise invalid("key", f"Linear API key: at most {KEY_LIMIT} characters.")
    return key.strip()


def teams(access, project_id, body):
    """The Linear teams the key reads, for the page's list. The key is used and not kept."""
    project = work_items.project_of(access, project_id)
    require_admin(access, project)
    key = key_given(body)
    try:
        rows = Linear(key).pages("teams", TEAMS, {})
    except LinearError as problem:
        raise refused(problem) from None
    rows = sorted(rows, key=lambda team: team["name"].lower())
    return {"teams": [{"id": team["id"], "key": team["key"], "name": team["name"]} for team in rows]}


def flag(body, name, what):
    value = body.get(name, False)
    if not isinstance(value, bool):
        raise invalid(name, f"{what}: true or false.")
    return value


def start(access, project_id, body):
    """Queue an import, or a preview of one. Whatever is wrong with the key, the team or the project is said now."""
    project = work_items.project_of(access, project_id)
    require_admin(access, project)
    key = key_given(body)
    team_id = body.get("team_id")
    if not isinstance(team_id, str) or not team_id.strip():
        raise invalid("team_id", "Team: choose the Linear team to import.")
    preview, overwrite = flag(body, "preview", "Preview"), flag(body, "overwrite", "Take Linear's version")
    expire(LinearRun.objects.filter(project=project))
    if LinearRun.objects.filter(project=project, status__in=ACTIVE).exists():
        raise TeamosError(
            f"An import from Linear is running in the {project.name} project already: wait for it to end.",
            code="running",
            status=409,
        )
    try:
        team = Linear(key).ask(TEAM, {"id": team_id.strip()}).get("team")
    except LinearError as problem:
        raise refused(problem) from None
    if not team:
        raise invalid("team_id", "Team: the API key reads no such Linear team.")
    refusal = why_not(access.workspace, project, team)
    if refusal:
        raise TeamosError(refusal, code="linear", status=409)
    with transaction.atomic():
        run = LinearRun.objects.create(
            workspace=access.workspace,
            project=project,
            preview=preview,
            overwrite=overwrite,
            team_id=team["id"],
            team_key=team["key"],
            team_name=team["name"],
            key=sealed(key),
            started_by=access.user,
        )
        for old in runs_of(project)[KEPT:]:
            old.delete()
        transaction.on_commit(lambda: queue(run.id))
    return {"run": run_dict(run)}


def queue(run_id):
    from .tasks import import_linear  # tasks imports this module, for its job

    try:
        import_linear.delay(str(run_id))
    except Exception as problem:  # the broker cannot be reached
        log_exception(problem)
        end(run_id, error="The import could not be started: Plane's worker queue cannot be reached. Try again.")


def untie(access, project_id):
    """Take the project's tie to its Linear team away, so the team can come into another project, or another
    team into this one. What the import made stays as it is, with Linear's ids: importing the same team here again
    ties the project again and finds it. Not while a run waits or works, which would tie it again."""
    project = work_items.project_of(access, project_id)
    require_admin(access, project)
    expire(LinearRun.objects.filter(project=project))
    runs = list(runs_of(project)[:KEPT])
    team = team_of(project, runs)
    if team is None:
        raise TeamosError(f"The {project.name} project is not tied to a Linear team.", code="not_tied", status=409)
    if any(run.status in ACTIVE for run in runs):
        raise TeamosError(
            f"An import from Linear is running in the {project.name} project: wait for it to end, then untie it.",
            code="running",
            status=409,
        )
    named = f"the Linear team {team['name']} ({team['key']})" if team["name"] else "its Linear team"
    with transaction.atomic():
        # As the import sets them (Import.date): the two columns, not Plane's save() and what it does besides.
        Project.objects.filter(pk=project.pk).update(external_source=None, external_id=None)
        access.record(
            "project",
            "linear_untied",
            "project",
            project.id,
            f"Untied the {project.name} project from {named}",
            before={"external_source": SOURCE, "external_id": team["id"]},
            after={"external_source": None, "external_id": None},
        )
    return {"untied": team, "message": f"Untied the {project.name} project from {named}."}


# ---- the run, in the worker ---------------------------------------------------------------------------
def end(run_id, **values):
    LinearRun.objects.filter(id=run_id, status__in=ACTIVE).update(
        key=None, stage="", finished_at=timezone.now(), **{"status": LinearRunStatus.FAILED, **values}
    )


def work(run_id):
    """Do the queued run. What it did, or why it failed, is kept on its row; the key goes either way."""
    now = timezone.now()
    claimed = LinearRun.objects.filter(id=run_id, status=LinearRunStatus.QUEUED).update(
        status=LinearRunStatus.RUNNING, started_at=now, stage="Reading from Linear"
    )
    if not claimed:
        return "not waiting"
    run = LinearRun.objects.select_related("workspace", "started_by").get(id=run_id)
    try:
        result = do(run)
    except LinearError as problem:
        end(run.id, error=str(problem))
        return "failed"
    except Exception as problem:
        # describe() logs an unexpected error and gives the reason, as the API would.
        end(run.id, error=describe(problem)[1]["error"])
        return "failed"
    end(run.id, status=LinearRunStatus.DONE, result=result)
    return "done"


def do(run):
    key = unsealed(run.key)
    if not key:
        raise LinearError("The API key was not kept: start the import again.")
    if run.started_by is None:
        raise LinearError("The person who started the import has no account any more: start it again.")
    project = Project.objects.filter(id=run.project_id, archived_at__isnull=True).first()
    if project is None:
        raise LinearError("The project was archived or deleted before the import began.")
    linear = Linear(key)
    document = read_team(linear, run.team_key)
    if document["team"]["id"] != run.team_id:
        raise LinearError(f"The Linear team {run.team_name} has another key now: start the import again.")
    LinearRun.objects.filter(id=run.id).update(
        stage="Working out what would come" if run.preview else f"Writing into {project.name}"
    )
    # A preview fetches no files: it would store them only to remove them.
    job_ = Import(
        run.workspace, run.started_by, document, None if run.preview else linear, None, run.overwrite, project
    )
    with transaction.atomic():
        job_.run()
        if run.preview:
            transaction.set_rollback(True)
    notes = [note for note in job_.notes if not (run.preview and note.startswith(FILE_NOTE))]
    return {
        "read": {name: len(document[name]) for name in READS},
        "added": dict(job_.made),
        "changed": dict(job_.changed),
        "notes": notes[:NOTES],
        "more_notes": max(0, len(notes) - NOTES),
    }


# ---- views ------------------------------------------------------------------------------------------
class LinearImportState(WorkspaceEndpoint):
    """GET /api/teamos/workspaces/<slug>/projects/<project_id>/linear/: the team the project is tied to, the run
    in progress and the ones before. POST: start an import, or a preview, {key, team_id, preview, overwrite}."""

    def get(self, request, slug, project_id):
        return Response(state(self.access, project_id), status=status.HTTP_200_OK)

    def post(self, request, slug, project_id):
        return Response(start(self.access, project_id, request.data), status=status.HTTP_202_ACCEPTED)


class LinearTeams(WorkspaceEndpoint):
    """POST /api/teamos/workspaces/<slug>/projects/<project_id>/linear/teams/: the teams a key reads, {key}."""

    def post(self, request, slug, project_id):
        return Response(teams(self.access, project_id, request.data), status=status.HTTP_200_OK)


class LinearUntie(WorkspaceEndpoint):
    """POST /api/teamos/workspaces/<slug>/projects/<project_id>/linear/untie/: take the project's tie to its
    Linear team away. What the import made stays."""

    def post(self, request, slug, project_id):
        return Response(untie(self.access, project_id), status=status.HTTP_200_OK)
