# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""What TeamOS corrects in Plane's public API for files (plane/api/views/asset.py): only who may change a file
confirms its upload, and an upload is never marked as not done. Plane stops serving a file that is marked so, and
its daily job removes it a week later, so a key could make someone else's attachment go."""

from unittest.mock import patch

import pytest
from rest_framework.test import APIClient

from plane.db.models import APIToken, FileAsset, ProjectMember

from .conftest import make_project

NOT_YOURS = "You may not change this file: its uploader or an admin of its project can."
ONLY_TRUE = "is_uploaded can only be true: a file's upload is confirmed, never taken back."


@pytest.fixture
def files(company):
    """A project with the head as its admin and the handler and the newcomer as members, and an attachment the
    handler uploaded long ago."""
    project = make_project(company)
    for who, role in (("head", 20), ("handler", 15), ("newcomer", 15)):
        ProjectMember.objects.create(project=project, member=company[who], workspace=company["ws"], role=role)
    asset = FileAsset.objects.create(
        attributes={"name": "survey.pdf", "type": "application/pdf", "size": 10},
        asset="harbour/survey.pdf",
        size=10,
        workspace=company["ws"],
        project=project,
        entity_type=FileAsset.EntityTypeContext.ISSUE_ATTACHMENT,
        is_uploaded=True,
        storage_metadata={"ContentLength": 10},
    )
    FileAsset.objects.filter(id=asset.id).update(created_by=company["handler"])
    return {**company, "project": project, "asset": asset}


def mark(files, who, **body):
    token = APIToken.objects.create(user=files[who], label="test", user_type=0)
    client = APIClient()
    client.credentials(HTTP_X_API_KEY=token.token)
    with patch("plane.api.views.asset.get_asset_object_metadata"):
        return client.patch(f"/api/v1/workspaces/harbour/assets/{files['asset'].id}/", body, format="json")


def uploaded(files):
    return FileAsset.objects.get(id=files["asset"].id).is_uploaded


@pytest.mark.django_db
class TestConfirmingAnUpload:
    def test_another_member_cannot_mark_someone_s_file_as_not_uploaded(self, files):
        answer = mark(files, "newcomer", is_uploaded=False)
        assert (answer.status_code, answer.json()["error"]) == (403, NOT_YOURS)
        assert uploaded(files)

    def test_another_member_cannot_confirm_it_either(self, files):
        FileAsset.objects.filter(id=files["asset"].id).update(is_uploaded=False)
        assert mark(files, "newcomer", is_uploaded=True).status_code == 403
        assert not uploaded(files)

    @pytest.mark.parametrize("value", [False, "false", 0, None])
    def test_not_even_its_uploader_takes_an_upload_back(self, files, value):
        answer = mark(files, "handler", is_uploaded=value)
        assert (answer.status_code, answer.json()["error"]) == (400, ONLY_TRUE)
        assert uploaded(files)

    def test_an_admin_of_the_project_does_not_take_it_back_either(self, files):
        assert mark(files, "head", is_uploaded=False).status_code == 400
        assert uploaded(files)

    def test_the_uploader_confirms_their_upload(self, files):
        FileAsset.objects.filter(id=files["asset"].id).update(is_uploaded=False)
        assert mark(files, "handler", is_uploaded=True).status_code == 204
        assert uploaded(files)

    def test_an_admin_of_the_project_confirms_it_too(self, files):
        FileAsset.objects.filter(id=files["asset"].id).update(is_uploaded=False)
        assert mark(files, "head", is_uploaded=True).status_code == 204
        assert uploaded(files)
