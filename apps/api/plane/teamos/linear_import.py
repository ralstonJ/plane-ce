# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Writing a Linear team (the document linear.py reads) into a workspace, as one project (ADR 0029): a project
it makes (the command), or one that is there (the project's settings, linear_runs.py).

    Linear                          here
    a team                          a project, with the team's key as its identifier; or the project given, which
                                    keeps its own name and identifier and is tied to the team from then on
    a project                       a module (its text and milestones in the module's description)
    a cycle, a state, a label       the same
    a milestone                     a label on its work items
    an issue                        a work item with the same number, text, dates, people and parent
    an issue's changes of cycle     the work item's activity, as Plane writes it, each at the time it had in Linear
    a comment, a relation           the same
    an attachment (a link)          a link of the work item, beside one to the issue in Linear
    a document, project updates     pages of the project
    a file uploaded to Linear       a file here

Every row keeps Linear's id (external_source "linear", external_id), so running it again finds what it made: it adds
what is new, and changes a work item, comment or page only when Linear's is the later edit (with overwrite: always).
A row deleted here stays deleted, and nothing is ever deleted here because it is gone from Linear.

It is history, not news: rows are written with Plane's models, not through its activity task, so no one is notified,
no webhook is sent and no task rule runs. The whole import is one transaction, with one row in the audit trail.
"""

import datetime
import hashlib
import re
import uuid
from collections import Counter, defaultdict
from io import BytesIO
from urllib.parse import unquote, urlsplit
from zoneinfo import ZoneInfo

from crum import impersonate
from django.db import transaction
from django.utils.dateparse import parse_date, parse_datetime
from django.utils.html import escape, strip_tags
from rest_framework.serializers import ValidationError

from . import audit
from .linear import LinearError, to_html
from .plane import (
    ROLE,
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
    Project,
    ProjectPage,
    S3Storage,
    State,
    WorkspaceMember,
    add_project_member,
    create_project,
    log_exception,
    sanitize_filename,
)

SOURCE = "linear"
NAME_LIMIT = 255
PRIORITY = {1: "urgent", 2: "high", 3: "medium", 4: "low"}
GROUP = {
    "triage": "backlog",  # Plane hides its own triage states from every list, so Linear's is a backlog state
    "backlog": "backlog",
    "unstarted": "unstarted",
    "started": "started",
    "completed": "completed",
    "canceled": "cancelled",
    "duplicate": "cancelled",
}
GROUP_ORDER = ["backlog", "unstarted", "started", "completed", "cancelled"]
MODULE_STATUS = {"started": "in-progress", "canceled": "cancelled"}  # the others have the same name
HEALTH = {"onTrack": "On track", "atRisk": "At risk", "offTrack": "Off track"}
FORBIDDEN = re.compile(r"[&+,:;$^}{*=?@#|'<>.()%!-]+")  # Plane's, for a project's name and identifier


def ref(row, field):
    """The id of the row's field in Linear, or None."""
    return (row.get(field) or {}).get("id")


def moment(text):
    return parse_datetime(text) if text else None


def day(text):
    return parse_date(text[:10]) if text else None


def cut(text):
    text = (text or "").strip()
    return text if len(text) <= NAME_LIMIT else text[: NAME_LIMIT - 1] + "…"


def why_not(workspace, project, team):
    """Why the Linear team cannot come into the project, or None. A project is tied to the team of its first
    import, and a team to one project, so a second run finds what the first one made. An admin of the project
    unties them (linear_runs.untie)."""
    if project.archived_at:
        return f"The project {project.name} is archived: restore it first."
    tied = (project.external_source or None, project.external_id or None)
    if tied not in ((None, None), (SOURCE, team["id"])):
        return (
            f"The project {project.name} holds another import already, so the Linear team {team['name']} cannot "
            "come into it: import a second team into a project of its own."
        )
    elsewhere = (
        Project.objects.filter(workspace=workspace, external_source=SOURCE, external_id=team["id"])
        .exclude(pk=project.pk)
        .first()
    )
    if elsewhere is not None:
        return (
            f"The Linear team {team['name']} was imported into the project {elsewhere.name} already: import it "
            f"again there, or untie {elsewhere.name} from the team first (its settings, Import from Linear)."
        )
    return None


class Import:
    """One run. linear: the API to fetch uploaded files with, or None to leave them as links to Linear."""

    def __init__(self, workspace, actor, document, linear=None, identifier=None, overwrite=False, project=None):
        self.workspace, self.actor, self.document = workspace, actor, document
        self.into = project  # the project it is written into, or None to make one for the team
        self.renumbered = []  # (Linear's key, the key here) of work items whose number was taken
        self.linear, self.identifier, self.overwrite = linear, identifier, overwrite
        self.made, self.changed = Counter(), Counter()
        self.notes = []  # what a person should know: people not found, numbers taken, files left in Linear
        self.unmatched = Counter()  # assignees with no login here
        self.stored = []  # keys in Plane's storage, removed again when the import fails

    # ---- finding and making rows ----
    def found(self, model, linear_id, **scope):
        """The row made before from this id of Linear's, deleted here or not."""
        rows = model.all_objects.filter(external_source=SOURCE, external_id=linear_id, **(scope or self.scope))
        return rows.order_by("-created_at").first()

    @property
    def scope(self):
        return {"project": self.project}

    def make(self, model, by=None, at=None, **values):
        """A row made by the person (else the one who runs the import), dated as in Linear."""
        with impersonate(by or self.actor):
            row = model.objects.create(**values)
        if at:
            self.date(row, created_at=at)
        return row

    def date(self, row, **values):
        """Columns Django or Plane's save() would set by themselves."""
        type(row).all_objects.filter(pk=row.pk).update(**values)
        for name, value in values.items():
            setattr(row, name, value)

    def newer(self, row, edited):
        return self.overwrite or (edited is not None and edited > row.updated_at)

    def free_name(self, model, name):
        """The name, or with a number after it when the project has one already."""
        name, n = cut(name) or "Untitled", 1
        candidate = name
        while model.objects.filter(project=self.project, name=candidate).exists():
            n += 1
            candidate = f"{name[: NAME_LIMIT - 6]} ({n})"
        return candidate

    # ---- the run ----
    def run(self):
        try:
            with transaction.atomic():
                self.people()
                self.the_project()
                self.states()
                self.labels()
                self.estimates()
                self.cycles()
                self.modules()
                self.issues()
                self.moves()
                self.parents()
                self.relations()
                self.links()
                self.comments()
                self.pages()
                self.finish()
        except BaseException:
            self.discard()
            raise
        return self

    def discard(self):
        """Remove the files stored for an import that was not kept."""
        if not self.stored:
            return
        try:
            S3Storage().delete_files(self.stored)
        except Exception as problem:
            log_exception(problem)
        self.stored = []

    def finish(self):
        for name, count in self.unmatched.most_common():
            self.notes.append(
                f"{name} has no login in the {self.workspace.name} workspace, so {count} work item(s) were left "
                "without an assignee. Once they join, import again, taking Linear's version everywhere."
            )
        if len(self.renumbered) > 10:
            first = ", ".join(f"{there} is {here}" for there, here in self.renumbered[:10])
            self.notes.append(
                f"{len(self.renumbered)} work items have another number here, because work items made here had "
                f"theirs: {first}, and {len(self.renumbered) - 10} more. Each has a link to its issue in Linear."
            )
        else:
            self.notes += [
                f"{there} is {here} here: a work item made here has its number." for there, here in self.renumbered
            ]
        audit.record(
            self.workspace,
            self.actor,
            "project",
            "linear_imported",
            "project",
            self.project.id,
            f"Imported the Linear team {self.document['team']['name']} into {self.project.identifier}: "
            f"{self.sum_up(self.made)} added, {self.sum_up(self.changed)} changed",
            after={"added": dict(self.made), "changed": dict(self.changed), "read_at": self.document["read_at"]},
        )

    @staticmethod
    def sum_up(counter):
        return ", ".join(f"{count} {name}" for name, count in counter.items()) or "nothing"

    # ---- people ----
    def people(self):
        members = {
            m.member.email.lower(): m
            for m in WorkspaceMember.objects.filter(workspace=self.workspace, is_active=True).select_related("member")
            if m.member.email
        }
        self.names, self.members = {}, {}
        for user in self.document["users"]:
            self.names[user["id"]] = user["displayName"] if "@" in user["name"] else user["name"]
            member = members.get((user["email"] or "").lower())
            if member is not None:
                self.members[user["id"]] = member
        self.joined = set()

    def user(self, linear_id):
        """The login here of a Linear user, made a member of the project, or None."""
        member = self.members.get(linear_id)
        if member is None:
            return None
        if linear_id not in self.joined:
            add_project_member(self.project, member.member, min(member.role, ROLE.MEMBER.value))
            self.joined.add(linear_id)
        return member.member

    # ---- the project and its settings ----
    def the_project(self):
        team = self.document["team"]
        if self.into is not None:
            return self.given(self.into, team)
        project = Project.objects.filter(
            workspace=self.workspace, external_source=SOURCE, external_id=team["id"]
        ).first()
        if project is not None:
            if project.archived_at:
                raise LinearError(f"The project {project.name} is archived: restore it first.")
            self.project = project
            add_project_member(project, self.actor, ROLE.ADMIN.value)
            return
        identifier = (self.identifier or FORBIDDEN.sub("", team["key"])).upper()
        name = " ".join(FORBIDDEN.sub(" ", team["name"]).split())
        taken = Project.objects.filter(workspace=self.workspace, identifier=identifier).first()
        if taken is not None:
            raise LinearError(
                f"The project {taken.name} has the identifier {identifier} already: choose another with --identifier."
            )
        if Project.objects.filter(workspace=self.workspace, name=name).exists():
            raise LinearError(
                f"The {self.workspace.name} workspace has a project named {name} already: rename it first."
            )
        try:
            self.project = create_project(
                self.actor,
                self.workspace,
                {
                    "name": name,
                    "identifier": identifier,
                    "description": team.get("description") or "",
                    "network": 0 if team.get("visibility") == "private" else 2,
                    "cycle_view": True,
                    "module_view": True,
                    "page_view": True,
                    "external_source": SOURCE,
                    "external_id": team["id"],
                },
            )
        except ValidationError as problem:
            raise LinearError(f"The project {name} ({identifier}) could not be made: {problem.detail}") from None
        self.made["project"] += 1

    def given(self, project, team):
        """Write into a project that is there. It is tied to the team from its first import, so another team's
        issues never land among this one's; what the team has is turned on in it."""
        refusal = why_not(self.workspace, project, team)
        if refusal:
            raise LinearError(refusal)
        tied = (project.external_source or None, project.external_id or None)
        self.project = project
        add_project_member(project, self.actor, ROLE.ADMIN.value)
        turned_on = {
            "cycle_view": bool(self.document["cycles"]),
            "module_view": bool(self.document["projects"]),
            "page_view": bool(self.document["documents"] or self.document["updates"]),
        }
        changes = {name: True for name, wanted in turned_on.items() if wanted and not getattr(project, name)}
        if tied[0] != SOURCE:
            changes.update(external_source=SOURCE, external_id=team["id"])
        if changes:
            self.date(project, **changes)
        key = FORBIDDEN.sub("", team["key"]).upper()
        if key != project.identifier:
            self.notes.append(
                f"The project keeps its identifier: Linear's {key}-1 is {project.identifier}-1 here, and so on."
            )

    def states(self):
        self.state = {}
        used = {ref(issue, "state") for issue in self.document["issues"]}
        default = ref(self.document["team"], "defaultIssueState")
        rows = sorted(self.document["states"], key=lambda s: (GROUP_ORDER.index(GROUP[s["type"]]), s["position"]))
        has_default = State.objects.filter(project=self.project, default=True).exists()
        for row in rows:
            if row["type"] == "triage" and row["id"] not in used:
                continue
            state = self.found(State, row["id"])
            if state is None:
                name = cut(row["name"])
                # Plane keeps a state named Triage for its intake.
                name = "Triage (Linear)" if name.lower() == "triage" else name
                state = State.objects.filter(project=self.project, name=name).first()
            if state is None:
                state = self.make(
                    State,
                    project=self.project,
                    name=name,
                    description=row.get("description") or "",
                    color=row["color"],
                    group=GROUP[row["type"]],
                    default=row["id"] == default and not has_default,
                    external_source=SOURCE,
                    external_id=row["id"],
                )
                self.made["states"] += 1
            if state.deleted_at is None:
                self.state[row["id"]] = state
        if not State.objects.filter(project=self.project, default=True).exists():
            first = State.objects.filter(project=self.project).order_by("sequence").first()
            if first is not None:
                self.date(first, default=True)

    def labels(self):
        self.label = {}
        rows = {row["id"]: row for row in self.document["labels"]}
        # Linear lists every team's labels: only those on this team's issues come, with their groups.
        wanted = {label for issue in self.document["issues"] for label in issue["labelIds"]} & set(rows)
        for linear_id in sorted(wanted, key=lambda i: rows[i]["name"]):
            parent = ref(rows[linear_id], "parent")
            if parent in rows:
                self.a_label(rows[parent])
            self.a_label(rows[linear_id], self.label.get(parent))
        names = {row["id"]: row["name"] for row in self.document["projects"]}
        used = {ref(issue, "projectMilestone") for issue in self.document["issues"]}
        for row in sorted(self.document["milestones"], key=lambda m: m["sortOrder"]):
            if row["id"] in used:
                said = f"A milestone of {names.get(ref(row, 'project'), 'a project')} in Linear."
                self.a_label({**row, "description": said, "color": "#5e6ad2"})

    def a_label(self, row, parent=None):
        if row["id"] in self.label:
            return
        label = self.found(Label, row["id"])
        if label is None:
            label = self.make(
                Label,
                project=self.project,
                workspace=self.workspace,
                name=self.free_name(Label, row["name"]),
                description=row.get("description") or "",
                color=row.get("color") or "",
                parent=parent,
                external_source=SOURCE,
                external_id=row["id"],
            )
            self.made["labels"] += 1
        if label.deleted_at is None:
            self.label[row["id"]] = label

    def estimates(self):
        self.point = {}
        values = sorted({issue["estimate"] for issue in self.document["issues"] if issue["estimate"] is not None})
        if not values:
            return
        estimate = Estimate.objects.filter(project=self.project, name="Linear").first()
        if estimate is None:
            estimate = self.make(Estimate, project=self.project, name="Linear", type="points", last_used=True)
        points = {point.value: point for point in EstimatePoint.objects.filter(estimate=estimate)}
        for value in values:
            text = f"{value:g}"
            if text not in points:
                points[text] = self.make(
                    EstimatePoint, project=self.project, estimate=estimate, key=len(points) + 1, value=text
                )
            self.point[value] = points[text]
        if self.project.estimate_id is None:
            self.date(self.project, estimate=estimate)

    # ---- cycles and modules ----
    def cycles(self):
        """A cycle keeps its days: the ones it has in the Linear team's time zone, in the project's own."""
        self.cycle = {}
        there, here = ZoneInfo(self.document["team"]["timezone"] or "UTC"), ZoneInfo(self.project.timezone)
        second = datetime.timedelta(seconds=1)
        for row in sorted(self.document["cycles"], key=lambda c: c["number"]):
            first = moment(row["startsAt"]).astimezone(there).date()
            last = (moment(row["endsAt"]) - second).astimezone(there).date()
            values = {
                "name": cut(row["name"]) or f"Cycle {row['number']:g}",
                "description": row.get("description") or "",
                # As Plane stores them (convert_to_utc): from a second past midnight to 23:59.
                "start_date": datetime.datetime.combine(first, datetime.time(0, 0, 1), tzinfo=here),
                "end_date": datetime.datetime.combine(last, datetime.time(23, 59), tzinfo=here),
            }
            cycle = self.found(Cycle, row["id"])
            if cycle is None:
                cycle = self.make(
                    Cycle,
                    project=self.project,
                    owned_by=self.actor,
                    timezone=self.project.timezone,
                    external_source=SOURCE,
                    external_id=row["id"],
                    **values,
                )
                self.made["cycles"] += 1
            elif self.overwrite and cycle.deleted_at is None:
                self.set(cycle, values, "cycles")
            if cycle.deleted_at is None:
                self.cycle[row["id"]] = cycle

    def set(self, row, values, counted, edited=None):
        """Change the columns that differ, and count the row when one does."""
        changes = {name: value for name, value in values.items() if getattr(row, name) != value}
        if changes:
            self.changed[counted] += 1
        if edited:
            changes["updated_at"] = edited
        if changes:
            self.date(row, **changes)

    def modules(self):
        self.module = {}
        milestones = {}
        for row in sorted(self.document["milestones"], key=lambda m: m["sortOrder"]):
            line = f"- {row['name']}" + (f" ({row['targetDate']})" if row["targetDate"] else "")
            milestones.setdefault(ref(row, "project"), []).append(line)
        # Plane puts the newest module first, as Linear lists them: the oldest is made first.
        for row in sorted(self.document["projects"], key=lambda p: p["createdAt"]):
            texts = [row.get("description"), row.get("content")]
            if row["id"] in milestones:
                texts.append("Milestones:\n" + "\n".join(milestones[row["id"]]))
            kind = row["status"]["type"]
            edited = moment(row["updatedAt"])
            values = {
                "description": "\n\n".join(text.strip() for text in texts if text and text.strip()),
                "status": MODULE_STATUS.get(kind, kind),
                "start_date": day(row["startDate"]),
                "target_date": day(row["targetDate"]),
                "lead": self.user(ref(row, "lead")),
            }
            module = self.found(Module, row["id"])
            if module is None:
                module = self.make(
                    Module,
                    at=moment(row["createdAt"]),
                    project=self.project,
                    name=self.free_name(Module, row["name"]),
                    external_source=SOURCE,
                    external_id=row["id"],
                    **values,
                )
                self.date(module, updated_at=edited)
                self.made["modules"] += 1
            elif module.deleted_at is None and self.newer(module, edited):
                self.set(module, values, "modules", edited)
            if module.deleted_at is not None:
                continue
            self.module[row["id"]] = module
            for member in row["members"]["nodes"]:
                user = self.user(member["id"])
                if user and not ModuleMember.objects.filter(module=module, member=user).exists():
                    self.make(ModuleMember, project=self.project, module=module, member=user)
            for link in row["externalLinks"]["nodes"]:
                if not ModuleLink.objects.filter(module=module, url=link["url"]).exists():
                    self.make(
                        ModuleLink, project=self.project, module=module, title=cut(link["label"]), url=link["url"]
                    )

    # ---- work items ----
    def issues(self):
        self.issue = {}
        # The last number in use, here or in Linear: an issue whose own number is taken gets one after it.
        ours = (
            IssueSequence.objects.filter(project=self.project).order_by("-sequence").values_list("sequence", flat=True)
        )
        self.spare = max([ours.first() or 0, *(int(row["number"]) for row in self.document["issues"])])
        for row in sorted(self.document["issues"], key=lambda i: i["number"]):
            edited = moment(row["updatedAt"])
            issue = self.found(Issue, row["id"])
            if issue is not None and issue.deleted_at is not None:
                continue
            new = issue is None
            if new:
                issue = self.new_issue(row)
            self.issue[row["id"]] = issue
            if not new and not self.newer(issue, edited):
                continue
            self.fill(issue, row, new, edited)

    def new_issue(self, row):
        creator = self.user(ref(row, "creator"))
        issue = self.make(
            Issue,
            by=creator,
            project=self.project,
            name=cut(row["title"]) or "Untitled",
            state=self.state.get(ref(row, "state")),
            external_source=SOURCE,
            external_id=row["id"],
        )
        # Plane numbers a work item by itself: it takes Linear's number instead, unless one made here has it.
        # Then it takes a number after every one of Linear's, so no later issue finds its own number taken.
        number = int(row["number"])
        taken = Issue.all_objects.filter(project=self.project, sequence_id=number).exclude(pk=issue.pk).exists()
        if taken:
            self.spare = max(self.spare, issue.sequence_id - 1) + 1
            number = self.spare
            self.renumbered.append((row["identifier"], f"{self.project.identifier}-{number}"))
        self.date(issue, sequence_id=number)
        IssueSequence.objects.filter(issue=issue).update(sequence=number)
        created = moment(row["createdAt"])
        self.date(issue, created_at=created)
        self.make(
            IssueActivity,
            at=created,
            project=self.project,
            issue=issue,
            actor=creator or self.actor,
            verb="created",
            comment="created the issue",
            epoch=created.timestamp(),
        )
        self.link(issue, row["url"], f"{row['identifier']} in Linear")
        self.made["work items"] += 1
        return issue

    def fill(self, issue, row, new, edited):
        """Everything of the issue but its parent, which may come later."""
        html = self.html(row["description"], issue=issue)
        if len(row["title"].strip()) > NAME_LIMIT:
            html = f"<p><strong>{escape(row['title'])}</strong></p>{html}"
        before = Counter(self.changed)
        values = {
            "name": cut(row["title"]) or "Untitled",
            "priority": PRIORITY.get(int(row["priority"] or 0), "none"),
            "state": self.state.get(ref(row, "state")) or issue.state,
            "estimate_point": self.point.get(row["estimate"]),
            "target_date": day(row["dueDate"]),
            "completed_at": moment(row["completedAt"]),
            "archived_at": day(row["archivedAt"]),
            **self.text(issue, html),
        }
        self.set(issue, values, "work items", edited)

        assignee = self.user(ref(row, "assignee"))
        if ref(row, "assignee") and assignee is None:
            self.unmatched[self.names.get(ref(row, "assignee"), "Someone in Linear")] += 1
        moved = [
            self.only(IssueAssignee, issue, "assignee", [assignee] if assignee else [], keep=assignee is None),
            self.only(IssueLabel, issue, "label", self.labels_of(row)),
            self.only(CycleIssue, issue, "cycle", [self.cycle.get(ref(row, "cycle"))]),
            self.only(ModuleIssue, issue, "module", [self.module.get(ref(row, "project"))]),
        ]
        if new:
            self.changed = before
            for person in {self.user(ref(row, "creator")), assignee} - {None}:
                self.make(IssueSubscriber, project=self.project, issue=issue, subscriber=person)
        elif any(moved) and self.changed == before:
            self.changed["work items"] += 1

    # ---- cycles a work item was in ----
    def moves(self):
        """When each work item was put in a cycle, moved to another or taken out: activity rows as Plane writes
        them itself (field "cycles"), dated as in Linear, so what counts a sprint reads one history for a cycle run
        in Linear and one run here. An issue in a cycle with no such change in its history (it was made in the
        cycle) joined when Linear says it did, else when it was made. The row that holds a work item in its cycle
        is dated at the time it joined. A change already written by an earlier run is not written twice."""
        history = defaultdict(list)
        for move in self.document.get("moves", []):
            history[move["issue"]].append(
                (moment(move["createdAt"]), move.get("fromCycleId"), move.get("toCycleId"), move.get("actorId"))
            )
        written = defaultdict(set)
        rows = IssueActivity.objects.filter(project=self.project, field="cycles")
        for issue_id, epoch in rows.values_list("issue_id", "epoch"):
            written[issue_id].add(epoch)
        for row in self.document["issues"]:
            issue, now = self.issue.get(row["id"]), ref(row, "cycle")
            if issue is None:
                continue
            steps = history[row["id"]]
            if now and not any(new == now for _, _, new, _ in steps):
                joined = moment(row.get("addedToCycleAt")) or moment(row["createdAt"])
                steps = sorted([*steps, (joined, None, now, ref(row, "creator"))], key=lambda step: step[0])
            for at, old, new, actor in steps:
                old, new = self.cycle.get(old), self.cycle.get(new)
                if (old is None and new is None) or at.timestamp() in written[issue.id]:
                    continue
                if old is None:
                    words = {"verb": "created", "comment": f"added cycle {new.name}"}
                elif new is None:
                    words = {"verb": "deleted", "comment": f"removed this issue from {old.name}"}
                else:
                    words = {"verb": "updated", "comment": f"updated cycle from {old.name} to {new.name}"}
                self.make(
                    IssueActivity,
                    at=at,
                    project=self.project,
                    issue=issue,
                    actor=self.user(actor) or self.actor,
                    field="cycles",
                    old_value=old.name if old else "",
                    new_value=new.name if new else "",
                    old_identifier=old.id if old else None,
                    new_identifier=new.id if new else None,
                    epoch=at.timestamp(),
                    **words,
                )
                self.made["cycle changes"] += 1
            if now in self.cycle:
                joined = [at for at, _, new, _ in steps if new == now][-1]
                CycleIssue.objects.filter(issue=issue, cycle=self.cycle[now]).update(created_at=joined)

    def labels_of(self, row):
        return [self.label.get(label) for label in [*row["labelIds"], ref(row, "projectMilestone")]]

    def only(self, model, issue, field, wanted, keep=False):
        """The work item's rows of the model are the wanted ones: the others go, but for those added here that did
        not come from Linear (a label or module made here). keep: nothing goes. Whether anything changed."""
        wanted = {row.pk: row for row in wanted if row is not None}
        have = {getattr(row, f"{field}_id"): row for row in model.objects.filter(issue=issue).select_related(field)}
        changed = False
        for key, row in have.items():
            ours = getattr(getattr(row, field), "external_source", SOURCE) != SOURCE
            # A work item is in one cycle, so another cycle's row goes even when the cycle was made here.
            if key not in wanted and not keep and not (ours and not (model is CycleIssue and wanted)):
                model.objects.filter(pk=row.pk).delete()
                changed = True
        for key, row in wanted.items():
            if key not in have:
                self.make(model, project=self.project, issue=issue, **{field: row})
                changed = True
        return changed

    @staticmethod
    def text(row, html):
        """The columns of a text, or none when it is the same. The editor's own copies of the old one go, and
        Plane makes them again from the HTML."""
        if row.description_html == html:
            return {}
        return {
            "description_html": html,
            "description_stripped": strip_tags(html),
            "description_json": {},
            "description_binary": None,
        }

    def parents(self):
        for row in self.document["issues"]:
            issue, parent = self.issue.get(row["id"]), self.issue.get(ref(row, "parent"))
            if issue and parent and (issue.parent_id is None or self.overwrite) and issue.parent_id != parent.id:
                self.date(issue, parent=parent)

    def relations(self):
        for row in self.document["relations"]:
            one, other = self.issue.get(ref(row, "issue")), self.issue.get(ref(row, "relatedIssue"))
            if one is None or other is None:
                continue
            kind = {"blocks": "blocked_by", "duplicate": "duplicate"}.get(row["type"], "relates_to")
            if kind == "blocked_by":
                one, other = other, one  # Linear says what blocks, Plane what is blocked
            pair = [one.id, other.id]
            # Deleted ones count: a relation removed here stays removed. Plane keeps one for each two work items.
            if IssueRelation.all_objects.filter(issue_id__in=pair, related_issue_id__in=pair).exists():
                continue
            self.make(IssueRelation, project=self.project, issue=one, related_issue=other, relation_type=kind)
            self.made["relations"] += 1

    def links(self):
        for row in self.document["attachments"]:
            issue = self.issue.get(ref(row, "issue"))
            if issue is not None and self.link(issue, row["url"], row["title"] or row["subtitle"]):
                self.made["links"] += 1

    def link(self, issue, url, title):
        if IssueLink.all_objects.filter(issue=issue, url=url).exists():
            return False
        self.make(IssueLink, project=self.project, issue=issue, url=url, title=cut(title) or None)
        return True

    def comments(self):
        made = {}
        for row in sorted(self.document["comments"], key=lambda c: c["createdAt"]):
            issue = self.issue.get(ref(row, "issue"))
            if issue is None:
                continue
            author, edited = self.user(ref(row, "user")), moment(row["updatedAt"])
            comment = self.found(IssueComment, row["id"])
            if comment is not None:
                made[row["id"]] = comment
                if comment.deleted_at is not None or not self.newer(comment, edited):
                    continue
            html = self.html(row["body"], issue=issue)
            if author is None:
                name = self.names.get(ref(row, "user")) or (row["externalUser"] or row["botActor"] or {}).get("name")
                html = f"<p><strong>{escape(name or 'Someone')}</strong> in Linear:</p>{html}"
            if comment is None:
                parent = made.get(ref(row, "parent"))
                comment = self.make(
                    IssueComment,
                    by=author,
                    at=moment(row["createdAt"]),
                    project=self.project,
                    issue=issue,
                    actor=author or self.actor,
                    comment_html=html,
                    parent=parent if parent and parent.deleted_at is None else None,
                    external_source=SOURCE,
                    external_id=row["id"],
                )
                made[row["id"]] = comment
                self.made["comments"] += 1
            elif comment.comment_html != html or comment.actor_id != (author or self.actor).id:
                comment.comment_html, comment.comment_json = html, {}
                comment.actor = author or self.actor
                with impersonate(author or self.actor):
                    comment.save()
                self.changed["comments"] += 1
            self.date(comment, updated_at=edited, edited_at=moment(row["editedAt"]))

    # ---- pages ----
    def pages(self):
        for row in self.document["documents"]:
            about = (row.get("project") or {}).get("name") or (row.get("issue") or {}).get("identifier")
            self.page(
                row["id"],
                row["title"] or "Untitled",
                (f"_From {about} in Linear._\n\n" if about else "") + (row["content"] or ""),
                self.user(ref(row, "creator")),
                moment(row["createdAt"]),
                moment(row["updatedAt"]),
            )
        names = {row["id"]: row["name"] for row in self.document["projects"]}
        by_project = {}
        for row in sorted(self.document["updates"], key=lambda u: u["createdAt"], reverse=True):
            by_project.setdefault(ref(row, "project"), []).append(row)
        for project, rows in by_project.items():
            if project not in names:
                continue
            parts = [
                f"## {row['createdAt'][:10]}: {HEALTH.get(row['health'], row['health'])}\n\n"
                f"_{self.names.get(ref(row, 'user'), 'Someone')}_\n\n{row['body']}"
                for row in rows
            ]
            self.page(
                f"updates-{project}",
                f"{names[project]}: project updates",
                "\n\n".join(parts),
                None,
                moment(rows[-1]["createdAt"]),
                max(moment(row["updatedAt"]) for row in rows),
            )

    def page(self, linear_id, name, text, owner, created, edited):
        page = self.found(Page, linear_id, workspace=self.workspace, projects=self.project)
        if page is not None and (page.deleted_at is not None or not self.newer(page, edited)):
            return
        new = page is None
        if new:
            page = self.make(
                Page,
                by=owner,
                at=created,
                workspace=self.workspace,
                name=name,
                owned_by=owner or self.actor,
                access=Page.PUBLIC_ACCESS,
                external_source=SOURCE,
                external_id=linear_id,
            )
            self.make(ProjectPage, workspace=self.workspace, project=self.project, page=page)
            self.made["pages"] += 1
        before = Counter(self.changed)
        self.set(page, {"name": name, **self.text(page, self.html(text, page=page))}, "pages", edited)
        if new:
            self.changed = before

    # ---- files ----
    def html(self, text, **owner):
        return to_html(text, lambda url, name, image: self.keep(url, name, image, **owner))

    def keep(self, url, name, image, issue=None, page=None):
        """A file uploaded to Linear, stored here for the work item or page: an image's asset id, or the address
        of another file. None leaves the link to Linear: there is no key to fetch it with, or it cannot be had."""
        address = url.split("?")[0].split("#")[0]
        kinds = FileAsset.EntityTypeContext
        kind = kinds.PAGE_DESCRIPTION if page else kinds.ISSUE_DESCRIPTION if image else kinds.ISSUE_ATTACHMENT
        # Linear's address can be longer than the column, so its digest is kept.
        digest = hashlib.sha256(address.encode()).hexdigest()
        asset = FileAsset.objects.filter(
            project=self.project,
            issue=issue,
            page=page,
            entity_type=kind,
            external_source=SOURCE,
            external_id=digest,
            is_deleted=False,
        ).first()
        if asset is None:
            if self.linear is None:
                self.left(name, "no API key was given to fetch it with")
                return None
            try:
                content, content_type = self.linear.file(url)
                asset = self.store(name, address, content, content_type, kind, digest, issue, page)
            except LinearError as problem:
                self.left(name, str(problem))
                return None
        return asset.id if image else asset.asset_url

    def left(self, name, reason):
        note = f'The file "{name}" is still a link to Linear: {reason.rstrip(".")}.'
        if note not in self.notes:
            self.notes.append(note)

    def store(self, name, address, content, content_type, kind, digest, issue, page):
        ending = urlsplit(address).path.rsplit("/", 1)[-1]
        name = sanitize_filename(name if "." in name else unquote(ending)) or "file"
        key = f"{self.workspace.id}/{uuid.uuid4().hex}-{name}"
        try:
            done = S3Storage().upload_file(BytesIO(content), key, content_type=content_type, extra_args={})
        except Exception as problem:  # the storage cannot be reached
            log_exception(problem)
            done = False
        if not done:
            raise LinearError("it could not be stored here")
        self.stored.append(key)
        self.made["files"] += 1
        return self.make(
            FileAsset,
            attributes={"name": name, "type": content_type, "size": len(content)},
            asset=key,
            size=len(content),
            workspace=self.workspace,
            project=self.project,
            issue=issue,
            page=page,
            entity_type=kind,
            external_source=SOURCE,
            external_id=digest,
            is_uploaded=True,
        )
