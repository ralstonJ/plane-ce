# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""A form sent to an inbound webhook (intake_hooks.py): the same address, secret, mapping, rules and log as a JSON
delivery, but as an HTML form sends it (multipart/form-data, or urlencoded), with files, which are attached to the
work item.

- Its text fields are the record a mapping reads: an input called "name" is {name}. One sent more than once is a list.
  {files.0.name} is the first file's name.
- The secret comes in a header, as for JSON, or in a hidden input called SECRET_FIELD, since a page's form cannot
  send headers. Whoever can see such a page can read it: it lets them send to this one hook, and nothing else.
- The files go to Plane's storage first and the work item is made after, so a file that cannot be stored leaves no
  work item without it, and a refused work item leaves no file (store, discard).
"""

import hashlib
import uuid

from django.conf import settings
from django.core.exceptions import RequestDataTooBig, SuspiciousOperation
from django.http import UnreadablePostError
from django.http.multipartparser import MultiPartParserError

from .errors import TeamosError
from .plane import S3Storage, log_exception, sanitize_filename

FORM_TYPES = ("multipart/form-data", "application/x-www-form-urlencoded")
SECRET_FIELD = "teamos_secret"
MAX_FILES = 10


def is_form(request):
    return (request.content_type or "").split(";")[0].strip().lower() in FORM_TYPES


def refused(message, code, status=400):
    return TeamosError(message, code=code, status=status)


def megabytes(size):
    return f"{size / 1024 / 1024:g} MB"


def read(request, size, text_limit):
    """(record, files): the form's text fields, its secret among them, and its files. size: the Content-Length."""
    if size > settings.FILE_SIZE_LIMIT + text_limit:
        raise refused(
            f"The form is larger than {megabytes(settings.FILE_SIZE_LIMIT)}, its files included.", "too_large", 413
        )
    form = getattr(request, "_request", request)  # Django's own request, which reads forms
    try:
        posted, sent = form.POST, form.FILES
    except RequestDataTooBig:
        raise refused("The form's text is too long.", "too_large", 413) from None
    except (MultiPartParserError, SuspiciousOperation, UnreadablePostError):
        raise refused("The form could not be read: send it as a browser does, with its files.", "bad_form") from None
    record = {key: values[0] if len(values) == 1 else values for key, values in posted.lists()}
    if sum(len(str(value).encode("utf-8")) for value in record.values()) > text_limit:
        raise refused(f"The form's text is longer than {text_limit // 1024} KB.", "too_large", 413)
    return record, [file for _, files in sent.lists() for file in files]


def check(files):
    """Each file as Plane's own attachments must be: a type Plane takes, not empty, and within the size limit."""
    if len(files) > MAX_FILES:
        raise refused(f"The form has {len(files)} files: at most {MAX_FILES} at a time.", "too_many_files")
    for file in files:
        if not sanitize_filename(file.name):
            raise refused("A file has no name.", "bad_file")
        if not file.size:
            raise refused(f'The file "{file.name}" is empty.', "bad_file")
        if file.size > settings.FILE_SIZE_LIMIT:
            raise refused(
                f'The file "{file.name}" is larger than {megabytes(settings.FILE_SIZE_LIMIT)}.', "too_large", 413
            )
        if file.content_type not in settings.ATTACHMENT_MIME_TYPES:
            raise refused(f'The file "{file.name}" is of a type that cannot be attached.', "bad_file")


def described(files):
    """The files as a mapping and the log name them: {files.0.name}."""
    return [{"name": sanitize_filename(f.name), "type": f.content_type, "size": f.size} for f in files]


def store(workspace, files):
    """The files put in Plane's storage: [{key, name, type, size, digest}], for plane.attach_file. All or none."""
    stored = []
    for file in files:
        name = sanitize_filename(file.name)
        content = hashlib.sha256()
        for chunk in file.chunks():
            content.update(chunk)
        file.seek(0)
        item = {
            "key": f"{workspace.id}/{uuid.uuid4().hex}-{name}",
            "name": name,
            "type": file.content_type,
            "size": file.size,
            "digest": content.hexdigest(),
        }
        try:
            # extra_args given, as upload_file's own default is one dictionary shared by every call.
            done = S3Storage().upload_file(file, item["key"], content_type=file.content_type, extra_args={})
        except Exception as problem:  # the storage cannot be reached
            log_exception(problem)
            done = False
        if not done:
            discard(stored)
            raise refused(
                f'The file "{name}" could not be stored, so no work item was made. Send the form again.',
                "not_stored",
                502,
            )
        stored.append(item)
    return stored


def discard(stored):
    """Stored files no work item has: removed, and a failure only logged, as the sender's answer is known."""
    if not stored:
        return
    try:
        S3Storage().delete_files([item["key"] for item in stored])
    except Exception as problem:
        log_exception(problem)
