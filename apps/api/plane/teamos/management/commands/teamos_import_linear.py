# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""manage.py teamos_import_linear: copy a Linear team (its issues, cycles, projects, comments, documents and files)
into a workspace, as one project. Run it again to bring what changed since. See plane/teamos/linear_import.py.

The API key is asked for, or read from LINEAR_API_KEY; it is never an argument, which the shell's history would
keep, and it is not stored. --save writes what was read to a file, and --from-file imports such a file without a key.
"""

import getpass
import json
import os

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from plane.teamos.linear import READS, Linear, LinearError, read_team
from plane.teamos.linear_import import Import
from plane.teamos.plane import ROLE, Workspace, WorkspaceMember


class Command(BaseCommand):
    help = "Copy a Linear team into a workspace, as one project. Run again to bring what changed."

    def add_arguments(self, parser):
        parser.add_argument("--workspace", help="the workspace's slug (its part of the address)")
        parser.add_argument("--team", help="the Linear team's key, such as ENG (not needed when there is one)")
        parser.add_argument("--as", dest="actor", help="the email of the workspace admin it is done as (the owner)")
        parser.add_argument("--identifier", help="the new project's identifier, instead of the team's key")
        parser.add_argument("--dry-run", action="store_true", help="say what would be done, and keep nothing")
        parser.add_argument(
            "--overwrite", action="store_true", help="take Linear's version even where the one here was edited later"
        )
        parser.add_argument("--save", metavar="FILE", help="write what was read from Linear to a JSON file")
        parser.add_argument("--from-file", metavar="FILE", help="import a file written by --save, without a key")

    def handle(self, *args, **options):
        try:
            self.work(options)
        except LinearError as problem:
            raise CommandError(str(problem)) from None

    def work(self, options):
        if not options["workspace"] and not options["save"]:
            raise CommandError("Say where to import with --workspace, or only write a file with --save.")
        # Whatever is wrong here is said before the key is asked for.
        workspace, actor = self.place(options) if options["workspace"] else (None, None)
        linear = None
        if options["from_file"]:
            document = self.read_file(options["from_file"])
        else:
            key = os.environ.get("LINEAR_API_KEY") or getpass.getpass("Linear API key: ")
            if not key.strip():
                raise CommandError("No Linear API key was given.")
            linear = Linear(key.strip())
            document = read_team(linear, options["team"], self.stdout.write)
        if options["save"]:
            with open(options["save"], "w", encoding="utf-8") as file:
                json.dump(document, file, ensure_ascii=False, indent=2)
            self.stdout.write(f"Wrote {options['save']}.")
        if workspace is None:
            return

        dry = options["dry_run"]
        # A dry run fetches no files: it would store them only to remove them.
        run = Import(workspace, actor, document, None if dry else linear, options["identifier"], options["overwrite"])
        with transaction.atomic():
            run.run()
            if dry:
                transaction.set_rollback(True)
        self.stdout.write(f"{'Would add' if dry else 'Added'}: {run.sum_up(run.made)}.")
        self.stdout.write(f"{'Would change' if dry else 'Changed'}: {run.sum_up(run.changed)}.")
        for note in run.notes:
            self.stdout.write(f"Note: {note}")
        if dry:
            self.stdout.write("Nothing was kept: this was a dry run.")
        else:
            self.stdout.write(self.style.SUCCESS(f"Done: the project {run.project.name} ({run.project.identifier})."))

    def place(self, options):
        workspace = Workspace.objects.filter(slug=options["workspace"]).first()
        if workspace is None:
            raise CommandError(f'There is no workspace "{options["workspace"]}".')
        email = options["actor"] or workspace.owner.email
        member = (
            WorkspaceMember.objects.filter(workspace=workspace, member__email__iexact=email, is_active=True)
            .select_related("member")
            .first()
        )
        if member is None or member.role != ROLE.ADMIN.value:
            raise CommandError(f"{email} is not an admin of the {workspace.name} workspace: name one with --as.")
        return workspace, member.member

    def read_file(self, path):
        try:
            with open(path, encoding="utf-8") as file:
                document = json.load(file)
        except (OSError, ValueError) as problem:
            raise CommandError(f"{path} could not be read: {problem}") from None
        if not isinstance(document, dict) or not {"team", "read_at", *READS} <= set(document):
            raise CommandError(f"{path} is not a file written by --save.")
        return document
