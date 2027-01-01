# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Hooks that pull: the hook fetches records from its source on a schedule (a Notion database, any JSON API) and
each record goes through the same mapping, mode and checks as a delivery (intake_hooks.apply_records).

The job "pull intake hooks" runs with the others every five minutes (jobs.py) and pulls each hook whose pull is
on, that is not paused, and whose every_minutes have passed since it last pulled. A pull reads at most
intake_sources.MAX_PAGES pages; where it stopped is kept (pull_state), so the next pull goes on from there. A
source longer than that is read a part at a time: a pull that stopped with more to read says so ("more"), and
the hook is due again at the job's next run, whatever its every_minutes, until the source's end is reached.
Each record is logged (channel "pull") with its result, as a delivery's are. A source that cannot be read is
kept as pull_error, shown on the hook's page, and tried again at the next due pull.

An admin of the project pulls at once with POST …/hooks/<id>/pull/. With {"from_start": true} the pull forgets
where the last one stopped and reads the source from its beginning: every record again, not only those changed
since. Each record updates the work item made for it, or makes one where there is none (one that was refused
before, or whose work item was deleted). Each request is one pull, so one part of a long source: whoever asks
pulls again while the answer says "more" (the hook's page does), and the job finishes what they leave.

One pull of a hook at a time (PULL_LOCK): two at once would read the same part twice, and the one that ended
last would put the other's place back. A request waits for the pull that is running and goes on from where it
stopped; the job leaves a hook that is being pulled for its next run.

A page is fetched with no transaction open, then applied in a short one that also keeps the hook's place. Making
a work item takes its project's lock (Issue.save) until the transaction ends: held over a fetch, nobody could
make a work item in that project while the source answered. So the pull's own lock is the session's, not a
transaction's, and a page that fails leaves the pages before it made, with the place after them.
"""

from contextlib import contextmanager

from django.db import connection, transaction
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response

from . import intake_hooks, intake_sources
from .errors import TeamosError, describe
from .intake_sources import SourceError
from .jobs import job
from .models import IntakeHook
from .models.intake import DeliveryChannel
from .views import WorkspaceEndpoint
from .work_items import project_of


# The advisory lock of a pull, with the hook's id (hashtext) as its second key: one pull of a hook at a time.
PULL_LOCK = 7_770_103
# What a pull reads of the hook and writes back: read again once the pull is this transaction's.
PULL_FIELDS = ("pull", "paused", "pull_state", "pull_error", "pulled_at")


def due(hook, now):
    pull = hook.pull or {}
    if not pull.get("enabled") or hook.paused:
        return False
    if hook.pulled_at is None:
        return True
    if intake_sources.more_to_read(hook) and not hook.pull_error:
        return True  # the last pull stopped part-way through the source: go on now, not after every_minutes
    return (now - hook.pulled_at).total_seconds() >= int(pull.get("every_minutes") or 0) * 60 - 30


@contextmanager
def holding(hook, wait=True):
    """The hook's pull is this connection's until the block ends, and the hook's place in its source is read
    again: a pull that ended meanwhile has moved it. Gives False, with wait=False, when another pull of the hook
    is running. A session lock, not a transaction's: a pull goes through several transactions."""
    key = [PULL_LOCK, str(hook.id)]
    with connection.cursor() as cursor:
        if wait:
            cursor.execute("SELECT pg_advisory_lock(%s, hashtext(%s))", key)
            held = True
        else:
            cursor.execute("SELECT pg_try_advisory_lock(%s, hashtext(%s))", key)
            held = cursor.fetchone()[0]
    try:
        if held:
            hook.refresh_from_db(fields=PULL_FIELDS)
        yield held
    finally:
        if held:
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_advisory_unlock(%s, hashtext(%s))", key)


def pull_hook(hook, now=None):
    """Pull the hook's source once. Returns {"counts": {result: n}, "pages": n, "error": reason or None, "more":
    whether it stopped at the page limit with more of the source to read}. Call it with no transaction open."""
    now = now or timezone.now()
    started = now.isoformat().replace("+00:00", "Z")
    counts = {key: 0 for key in ("created", "updated", "refused", "ignored")}
    pages, error, state = 0, None, dict(hook.pull_state or {})
    try:
        context = intake_hooks.context_of(hook)
        # Each turn of the loop fetches a page first, with no transaction open (intake_sources.pull_pages).
        for records, next_state in intake_sources.pull_pages(hook):
            pages += 1
            with transaction.atomic():
                outcomes = intake_hooks.apply_records(hook, context, records, DeliveryChannel.PULL, now)
                if outcomes:
                    intake_hooks.log_rows(hook, outcomes, DeliveryChannel.PULL, sender="pull")
                # The place is kept with the page's work items: a later page that fails does not read it again.
                hook.pull_state = next_state
                hook.save(update_fields=["pull_state", "updated_at"])
            state = next_state
            for outcome in outcomes:
                counts[outcome.result] += 1
        if hook.adapter != "notion" and not state.get("cursor"):
            state["since"] = started  # a JSON source's whole list was read: {$since} moves on to this pull
    except SourceError as problem:
        error = str(problem)
    except TeamosError as problem:  # the hook's template was removed, and the like
        error = describe(problem)[1]["error"]
    hook.pull_state, hook.pull_error, hook.pulled_at = state, error, now
    hook.save(update_fields=["pull_state", "pull_error", "pulled_at", "updated_at"])
    return {
        "counts": counts,
        "pages": pages,
        "error": error,
        "more": error is None and intake_sources.more_to_read(hook),
    }


@job("pull intake hooks", own_transactions=True)
def pull_due(workspace, today):
    """Every due pull of the workspace's hooks. {hook name: its counts, or its error}. It opens its own
    transactions (pull_hook): a hook that fails leaves the hooks pulled before it as they are."""
    now = timezone.now()
    hooks = (
        IntakeHook.objects.filter(workspace=workspace, paused=False, project__archived_at__isnull=True)
        .exclude(pull={})
        .select_related("project", "project__workspace", "template")
    )
    results = {}
    for hook in hooks:
        if not due(hook, now):
            continue
        with holding(hook, wait=False) as held:
            # Someone pulls it from its page right now: left for the next run. And one pulled since the list
            # was read may not be due any more.
            if not held or not due(hook, now):
                continue
            result = pull_hook(hook, now)
        results[hook.name] = result["error"] or result["counts"]
    return results


def pull_now(access, project_id, hook_id, from_start=False):
    project = project_of(access, project_id)
    intake_hooks.require_admin(access, project)
    hook = intake_hooks.hook_of(project, hook_id)
    if not isinstance(from_start, bool):
        raise intake_hooks.invalid("from_start", "From the start: true or false.")
    if not hook.pull:
        raise TeamosError(
            f'The hook "{hook.name}" does not pull: set what it pulls from first.', code="no_pull", status=409
        )
    if hook.paused:
        raise TeamosError(f'The hook "{hook.name}" is paused: turn it back on to pull.', code="paused", status=409)
    with holding(hook):
        if from_start:
            hook.pull_state = {}  # where the last pull stopped: without it the source is read from its beginning
        result = pull_hook(hook)
    access.record(
        "project",
        "hook_pulled",
        "intake_hook",
        hook.id,
        f'Pulled the hook "{hook.name}" of the {project.name} project{" from its start" if from_start else ""}: '
        + (result["error"] or ", ".join(f"{n} {key}" for key, n in result["counts"].items() if n) or "nothing new")
        + ("; the source has more, left for the next pull" if result["more"] else ""),
    )
    return result


class HookPull(WorkspaceEndpoint):
    """POST /api/teamos/workspaces/<slug>/projects/<project_id>/hooks/<id>/pull/: pull the hook's source now,
    from its beginning with {"from_start": true}. "more" in the answer: the source has more, read by the next pull."""

    def post(self, request, slug, project_id, hook_id):
        body = request.data if isinstance(request.data, dict) else {}
        result = pull_now(self.access, project_id, hook_id, from_start=body.get("from_start", False))
        return Response(result, status=status.HTTP_200_OK)
