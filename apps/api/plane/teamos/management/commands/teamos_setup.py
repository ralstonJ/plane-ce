# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""manage.py teamos_setup export|import --workspace <slug>: a workspace's setup as one JSON file.

    teamos_setup export --workspace acme > setup.json
    teamos_setup import --workspace acme [--as someone@acme.example] < setup.json

export writes the projects, fields, work item templates, dashboards and hooks to standard output: no work item, no
person and no secret. import reads such a file on standard input and adds what the workspace lacks, as the admin
named by --as (the workspace's owner without it); it changes nothing that is there, so it can be run again. It
says what it made, what was there already, and what it left out and why. See plane/teamos/setup_file.py.
"""

import json
import sys

from django.core.management.base import BaseCommand, CommandError

from plane.teamos import setup_file
from plane.teamos.create_rules import access_of
from plane.teamos.errors import TeamosError
from plane.teamos.plane import Workspace


class Command(BaseCommand):
    help = "Write a workspace's setup (templates, fields, dashboards, hooks) to a JSON file, or add one from it."

    def add_arguments(self, parser):
        parser.add_argument("action", choices=["export", "import"])
        parser.add_argument("--workspace", required=True, help="The workspace's slug.")
        parser.add_argument("--as", dest="email", help="import: the admin it runs as (default: the owner).")

    def handle(self, *args, **options):
        workspace = Workspace.objects.filter(slug=options["workspace"]).first()
        if workspace is None:
            raise CommandError(f'There is no workspace with the slug "{options["workspace"]}".')
        if options["action"] == "export":
            self.stdout.write(json.dumps(setup_file.exported(workspace), indent=2, default=str))
            return
        try:
            document = json.loads(sys.stdin.read() or "null")
        except json.JSONDecodeError as error:
            raise CommandError(f"The setup file is not JSON: {error}.") from error
        user = setup_file.importer_of(workspace, options["email"])
        access = access_of(user, workspace) if user else None
        if access is None:
            raise CommandError("The import runs as an admin of the workspace: name one with --as <email>.")
        try:
            answer = setup_file.applied(access, document)
        except TeamosError as error:
            raise CommandError(str(error.detail)) from error
        for kind in setup_file.KINDS:
            self.stdout.write(f"{kind}: {answer['made'][kind]} made, {answer['already'][kind]} already there")
        for note in answer["notes"]:
            self.stdout.write(f"- {note}")
