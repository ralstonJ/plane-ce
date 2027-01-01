# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Plane's emails carry TeamOS's name: in the subject, the text and the footer, and in place of Plane's logo."""

import re
from pathlib import Path
from unittest.mock import patch

import pytest
from django.conf import settings
from django.template.loader import render_to_string

from plane.bgtasks.workspace_invitation_task import workspace_invitation
from plane.db.models import User, Workspace, WorkspaceMemberInvite
from plane.utils.email import generate_plain_text_from_html

FOLDER = Path(settings.TEMPLATES[0]["DIRS"][0])
EMAILS = sorted(str(path.relative_to(FOLDER)) for path in (FOLDER / "emails").rglob("*.html"))
# A note asking for feedback on Plane's own forum and GitHub, in an email nothing sends.
PLANES_OWN_NOTE = "Note: Plane is still in its early days"


def test_there_are_emails():
    assert "emails/invitations/workspace_invitation.html" in EMAILS


@pytest.mark.parametrize("email", EMAILS)
def test_no_email_says_plane(email):
    source = (FOLDER / email).read_text()
    text = generate_plain_text_from_html(source).replace(PLANES_OWN_NOTE, "")
    assert not re.search(r"\bPlane\b", text)
    assert not re.search(r"<title>[^<]*\bPlane\b", source)
    assert "media.docs.plane.so/logo" not in source


@pytest.mark.django_db
def test_the_invitation():
    admin = User.objects.create(email="admin@teamos.invalid", username="admin", first_name="Ada", display_name="ada")
    company = Workspace.objects.create(name="Harbour Claims", slug="harbour", owner=admin)
    invited = WorkspaceMemberInvite.objects.create(
        workspace=company, email="new@teamos.invalid", role=15, token="plane-token"
    )
    with patch("plane.bgtasks.workspace_invitation_task.EmailMultiAlternatives") as mail:
        workspace_invitation(invited.email, company.id, invited.token, "http://teamos.invalid", admin.email)
    sent = mail.call_args.kwargs
    assert sent["subject"] == "Ada has invited you to join them in Harbour Claims on TeamOS"
    body = " ".join(sent["body"].split())
    assert "Join Harbour Claims on TeamOS" in body
    assert "Ada has invited you to collaborate with them in Harbour Claims workspace on TeamOS." in body
    assert "TeamOS Inc" in body


def test_the_code_email():
    page = render_to_string("emails/auth/magic_signin.html", {"code": "123456"})
    assert "Your login code for TeamOS" in page
