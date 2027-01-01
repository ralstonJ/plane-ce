# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""A form sent to an inbound webhook (intake_forms.py): its fields make the work item, its files are attached."""

import json

import pytest
from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework.test import APIClient

from plane.db.models import FileAsset, Issue
from plane.settings.storage import S3Storage
from plane.teamos import intake_forms
from plane.teamos.models import IntakeDelivery
from plane.teamos.system import USERNAME

from .test_intake_hooks import add, made, survey

FORM = {"name": "{name}"}


def hook_for(claims, **changes):
    answer = add(claims, name="Website form", mapping=FORM, **changes)
    assert answer.status_code == 201, answer.json()
    return answer.json()["hook"], answer.json()["secret"]


def pdf(name="claim.pdf", content=b"%PDF-1.4 the claim", kind="application/pdf"):
    return SimpleUploadedFile(name, content, content_type=kind)


def submit(hook, **fields):
    return APIClient().post(f"/api/teamos/hooks/{hook['id']}/", fields, format="multipart")


@pytest.fixture
def storage(monkeypatch):
    """Plane's storage, kept in a dictionary: {key: content}."""
    kept = {}

    def upload(self, file, key, content_type=None, extra_args=None):
        kept[key] = file.read()
        return True

    def delete(self, keys):
        for key in keys:
            kept.pop(key)
        return True

    monkeypatch.setattr(S3Storage, "upload_file", upload)
    monkeypatch.setattr(S3Storage, "delete_files", delete)
    return kept


@pytest.mark.django_db
class TestForms:
    def test_a_name_and_a_file_make_a_work_item_with_the_file(self, claims, storage):
        hook, secret = hook_for(claims)
        answer = submit(hook, teamos_secret=secret, name="Broken windscreen", file=pdf())
        assert answer.status_code == 201, answer.json()
        issue = Issue.objects.get(id=answer.json()["work_item"]["id"])
        assert issue.name == "Broken windscreen" and issue.project_id == claims["project"].id
        asset = FileAsset.objects.get(issue=issue)
        assert asset.entity_type == "ISSUE_ATTACHMENT" and asset.is_uploaded
        assert asset.attributes == {"name": "claim.pdf", "type": "application/pdf", "size": 18}
        assert asset.created_by.username == USERNAME
        assert storage == {str(asset.asset): b"%PDF-1.4 the claim"}
        assert answer.json()["files"] == [{"id": str(asset.id), "name": "claim.pdf", "size": 18, "attached": True}]

    def test_the_log_has_the_form_without_its_secret(self, claims, storage):
        hook, secret = hook_for(claims)
        submit(hook, teamos_secret=secret, name="Broken windscreen", file=pdf())
        row = IntakeDelivery.objects.get()
        assert json.loads(row.body) == {
            "name": "Broken windscreen",
            "files": [{"name": "claim.pdf", "type": "application/pdf", "size": 18}],
        }
        assert row.result == "created" and secret not in row.body

    def test_the_secret_in_a_header_several_files_and_none(self, claims, storage):
        hook, secret = hook_for(claims)
        client, url = APIClient(), f"/api/teamos/hooks/{hook['id']}/"
        body = {"name": "Two", "file": [pdf("a.pdf"), pdf("b.png", b"png", "image/png")]}
        answer = client.post(url, body, format="multipart", HTTP_X_TEAMOS_SECRET=secret)
        assert [f["name"] for f in answer.json()["files"]] == ["a.pdf", "b.png"]
        answer = submit(hook, teamos_secret=secret, name="No file")
        assert answer.status_code == 201 and answer.json()["files"] == []
        answer = client.post(
            url, f"name=Plain+form&teamos_secret={secret}", content_type="application/x-www-form-urlencoded"
        )
        assert answer.status_code == 201, answer.json()

    def test_without_the_secret_nothing_is_made_or_kept(self, claims, storage):
        hook, _ = hook_for(claims)
        assert submit(hook, name="X", file=pdf()).json()["code"] == "no_secret"
        assert submit(hook, name="X", file=pdf(), teamos_secret="wrong").json()["code"] == "wrong_secret"
        assert not Issue.objects.exists() and not storage
        assert set(IntakeDelivery.objects.values_list("body", flat=True)) == {None}

    def test_a_file_that_does_not_fit_is_refused_with_the_reason(self, claims, storage, monkeypatch):
        hook, secret = hook_for(claims)
        cases = [
            (
                pdf("run.exe", b"MZ", "application/x-msdownload"),
                'The file "run.exe" is of a type that cannot be attached.',
            ),
            (pdf("empty.pdf", b""), 'The file "empty.pdf" is empty.'),
            ([pdf()] * (intake_forms.MAX_FILES + 1), "The form has 11 files: at most 10 at a time."),
        ]
        for file, reason in cases:
            answer = submit(hook, teamos_secret=secret, name="X", file=file)
            assert answer.status_code == 400 and answer.json()["error"] == reason
        monkeypatch.setattr(settings, "FILE_SIZE_LIMIT", 10)
        answer = submit(hook, teamos_secret=secret, name="X", file=pdf())
        assert answer.status_code == 413
        assert not Issue.objects.exists() and not storage

    def test_a_refused_work_item_leaves_no_file(self, claims, storage):
        survey(claims)  # its Workshop name is required, and the form has none
        hook, secret = hook_for(claims)
        answer = submit(hook, teamos_secret=secret, name="X", file=pdf())
        assert answer.status_code == 400 and "Workshop name" in answer.json()["error"]
        assert not Issue.objects.exists() and not FileAsset.objects.exists() and not storage

    def test_a_file_that_cannot_be_stored_leaves_no_work_item(self, claims, storage, monkeypatch):
        hook, secret = hook_for(claims)
        monkeypatch.setattr(S3Storage, "upload_file", lambda *args, **kwargs: False)
        answer = submit(hook, teamos_secret=secret, name="X", file=pdf())
        assert answer.status_code == 502 and answer.json()["code"] == "not_stored"
        assert not Issue.objects.exists()

    def test_the_same_form_again_attaches_its_file_once(self, claims, storage):
        answer = add(claims, name="Form", mapping={**FORM, "external_id": "{ref}"})
        hook, secret = answer.json()["hook"], answer.json()["secret"]
        sent = {"teamos_secret": secret, "name": "X", "ref": "7"}
        assert submit(hook, **sent, file=pdf()).status_code == 201
        again = submit(hook, **sent, file=pdf())
        assert again.status_code == 200 and again.json()["files"][0]["attached"] is False
        assert FileAsset.objects.count() == 1 and len(storage) == 1

    def test_a_signed_hook_takes_no_form(self, claims, storage):
        hook, secret = made(claims, signature={"header": "X-Signature"}, signing_key="k" * 32)
        assert submit(hook, teamos_secret=secret, name="X").json()["code"] == "no_forms"


@pytest.mark.django_db
def test_the_file_reaches_the_real_storage(claims):
    hook, secret = hook_for(claims)
    answer = submit(hook, teamos_secret=secret, name="Stored", file=pdf())
    assert answer.status_code == 201, answer.json()
    key = str(FileAsset.objects.get(id=answer.json()["files"][0]["id"]).asset)
    try:
        found = S3Storage().get_object_metadata(key)
        assert (found["ContentLength"], found["ContentType"]) == (18, "application/pdf")
    finally:
        S3Storage().delete_files([key])
