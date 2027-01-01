# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""manage.py teamos_reset_two_factor <email>: remove a person's authenticator app, recovery codes and remembered
browsers, for when nobody can do it in God mode (the super admin lost their phone). While two-factor sign-in is
required they set up a new app at their next sign-in. See plane/teamos/two_factor.py."""

from django.core.management.base import BaseCommand, CommandError

from plane.teamos import two_factor
from plane.teamos.plane import User


class Command(BaseCommand):
    help = "Remove a person's two-factor sign-in, so that they can sign in and set it up again."

    def add_arguments(self, parser):
        parser.add_argument("email")

    def handle(self, *args, **options):
        email = options["email"].strip().lower()
        user = User.objects.filter(email=email).first()
        if user is None:
            raise CommandError(f"There is no account at {email}.")
        if not two_factor.forget(user):
            raise CommandError(f"{email} has no two-factor sign-in: nothing changed.")
        two_factor.logger.info("Two-factor sign-in of user %s was reset from the server", user.pk)
        self.stdout.write(f"Two-factor sign-in was removed for {email}.")
