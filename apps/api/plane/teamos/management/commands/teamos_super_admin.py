# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""manage.py teamos_super_admin: make the super admin from TEAMOS_ADMIN_EMAIL and TEAMOS_ADMIN_PASSWORD (plane.env),
once. The api's entrypoint runs it at every start; it changes nothing once the super admin is there, and with either
setting missing it says so and makes nothing. It never fails the start. See plane/teamos/super_admin.py."""

from django.core.management.base import BaseCommand

from plane.teamos import super_admin

SAID = {
    super_admin.CREATED: "The super admin was made from plane.env.",
    super_admin.MADE_ADMIN: "The account at TEAMOS_ADMIN_EMAIL was made the super admin; its password is unchanged.",
    super_admin.ALREADY: "The super admin is already there: nothing changed.",
}


class Command(BaseCommand):
    help = "Make the super admin (the service provider's instance admin) from plane.env, once."

    def handle(self, *args, **options):
        try:
            result = super_admin.ensure()
        except Exception as error:  # the api still starts; the log says why
            super_admin.log.exception("No super admin was made: %s", type(error).__name__)
            result = "error"
        if result in SAID:
            self.stdout.write(SAID[result])
        else:
            self.stdout.write(f"No super admin was made ({result}): the api's log says why.")
