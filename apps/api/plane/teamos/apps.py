# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

from django.apps import AppConfig


class TeamosConfig(AppConfig):
    # The label names our tables: a model Foo gets the table teamos_foo, beside Plane's own.
    name = "plane.teamos"
    label = "teamos"
    verbose_name = "TeamOS"

    def ready(self):
        from django.db.models.signals import post_delete, post_migrate, post_save

        from .jobs import ensure_schedules
        from .logins import on_member_change
        from .models import Person
        from .plane import WorkspaceMember, WorkspaceMemberInvite
        from .super_admin import drop_below_admin
        from .system import ensure_system_user
        from .workspaces import refresh_instance

        # Our beat rows (jobs.SCHEDULES), written after every migrate, as the migrator runs on each deploy.
        post_migrate.connect(ensure_schedules, sender=self, dispatch_uid="teamos-ensure-schedules")
        # The system user, made or repaired the same way: a migration of ours touches only teamos_* tables.
        post_migrate.connect(ensure_system_user, sender=self, dispatch_uid="teamos-system-user")
        # Plane keeps its instance answer for two hours; a new TEAMOS_MAX_WORKSPACES shows at once after a deploy.
        post_migrate.connect(refresh_instance, sender=self, dispatch_uid="teamos-refresh-instance")
        # An invitation changed below Admin no longer makes an instance admin (ADR 0023), whichever API changed it.
        post_save.connect(drop_below_admin, sender=WorkspaceMemberInvite, dispatch_uid="teamos-super-user-admin-only")
        # The logins are looked at again as soon as a member or a person of the chart changes (ADR 0050).
        for signal in (post_save, post_delete):
            for model in (WorkspaceMember, Person):
                signal.connect(on_member_change, sender=model, dispatch_uid=f"teamos-logins-{model.__name__}")
