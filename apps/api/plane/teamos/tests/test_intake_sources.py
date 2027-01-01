# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Reading an outside source (intake_sources.py): a delivery's signature, and a source's answer."""

import base64
import hashlib
import hmac
import json
from types import SimpleNamespace

from plane.teamos import intake_sources

KEY = "signing-key-for-tests"
BODY = b'{"alert": "disk"}'


def hook(monkeypatch, encoding="hex"):
    monkeypatch.setattr(intake_sources, "signing_key_of", lambda _hook: KEY)
    scheme = {"header": "X-Signature", "prefix": "sha256=", "encoding": encoding}
    return SimpleNamespace(signature=scheme, adapter="")


def signature(body=BODY):
    return "sha256=" + hmac.new(KEY.encode(), body, hashlib.sha256).hexdigest()


class TestSignature:
    def test_a_valid_one_passes(self, monkeypatch):
        assert intake_sources.signature_ok(hook(monkeypatch), BODY, {"X-Signature": signature()})

    def test_a_wrong_one_fails(self, monkeypatch):
        assert not intake_sources.signature_ok(hook(monkeypatch), BODY, {"X-Signature": signature(b"other")})

    def test_one_with_characters_beyond_ascii_fails_without_an_error(self, monkeypatch):
        """compare_digest raises TypeError on such a str: the delivery would get a 500, not a refusal."""
        assert not intake_sources.signature_ok(hook(monkeypatch), BODY, {"X-Signature": "sha256=caf\u00e9"})

    def test_base64(self, monkeypatch):
        digest = base64.b64encode(hmac.new(KEY.encode(), BODY, hashlib.sha256).digest()).decode()
        assert intake_sources.signature_ok(hook(monkeypatch, "base64"), BODY, {"X-Signature": "sha256=" + digest})


class Answer:
    """A streamed answer: its parts, as requests hands them over, and whether it was closed."""

    def __init__(self, parts, status_code=200, headers=None):
        self.parts, self.status_code, self.headers, self.closed = parts, status_code, headers or {}, False
        self.read = 0

    def iter_content(self, size):
        for part in self.parts:
            self.read += 1
            yield part

    def close(self):
        self.closed = True

    @property
    def content(self):  # what reading the whole body at once would give
        return b"".join(self.parts)

    @property
    def text(self):
        return self.content.decode()

    def json(self):
        return json.loads(self.content)


def answering(monkeypatch, answer):
    asked = {}

    def fetch(method, url, **kwargs):
        asked.update(kwargs)
        return answer

    monkeypatch.setattr(intake_sources, "pinned_fetch", fetch)
    return asked


class TestFetching:
    def test_the_answer_is_read_as_it_comes(self, monkeypatch):
        answer = Answer([b'{"results": ', b"[1, 2]}"])
        asked = answering(monkeypatch, answer)
        assert intake_sources.fetch_json("GET", "https://api.example.com/x", {}) == {"results": [1, 2]}
        assert asked["stream"] is True and answer.closed

    def test_reading_stops_past_the_cap(self, monkeypatch):
        monkeypatch.setattr(intake_sources, "MAX_RESPONSE", 10)
        answer = Answer([b"0123456", b"789abc", b"never read"])
        answering(monkeypatch, answer)
        try:
            intake_sources.fetch_json("GET", "https://api.example.com/x", {})
        except intake_sources.SourceError as refusal:
            assert "answered with more than" in str(refusal)
        else:
            raise AssertionError("an answer past the cap was read")
        assert answer.read == 2 and answer.closed

    def test_a_source_that_trickles_is_cut_off(self, monkeypatch):
        clock = iter([0, 30, 61, 90])
        monkeypatch.setattr(intake_sources.time, "monotonic", lambda: next(clock))
        answer = Answer([b"{", b'"a"', b": 1}"])
        answering(monkeypatch, answer)
        try:
            intake_sources.fetch_json("GET", "https://api.example.com/x", {})
        except intake_sources.SourceError as refusal:
            assert str(refusal) == "api.example.com took more than 60 seconds to answer."
        else:
            raise AssertionError("a trickling answer was waited for")
        assert answer.closed
