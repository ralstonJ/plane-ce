# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""What Plane's own test suite (plane/tests) needs from TeamOS.

Plane's tests are written for Plane's roles, so in them a workspace admin invites admins and changes roles, as in
Plane, where TeamOS leaves that to the super user (members.SUPER_USER_ONLY_ROLES); they invite by address alone, so
an invitation needs no name there (ADR 0022); and they change their own name in profile settings (ADR 0024).
Plane's conftest imports the fixture with one marked line; our own tests (plane/teamos/tests) keep the real rules.
"""

import pytest

from . import invitations, members, names


@pytest.fixture(autouse=True)
def teamos_members_as_plane(monkeypatch):
    """Every workspace in Plane's tests gives its people Plane's rights."""
    monkeypatch.setattr(members, "SUPER_USER_ONLY_ROLES", False)
    monkeypatch.setattr(invitations, "NAMES_REQUIRED", False)
    monkeypatch.setattr(names, "FROM_THE_CHART", False)
