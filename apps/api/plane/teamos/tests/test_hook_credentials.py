# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""A hook's credentials stay with the site they were given for (intake_hooks.apply_settings): an admin who points
the hook at another site enters credentials for it, and the saved ones are never sent there. They are never sent
over plain http."""

import pytest

from plane.teamos import intake_sources
from plane.teamos.models import IntakeHook

from .harbour import client_for
from .test_intake_hooks import made, url

TOKEN = {"header": "Authorization", "value": "Bearer of-the-first-admin"}
NEEDED = "Credentials: the hook now reads another site (evil.example.net, not alerts.example.com)."


def pulling(claims, address="https://alerts.example.com/open", **changes):
    hook, _ = made(claims, pull={"url": address, "records_path": "alerts"}, credentials=TOKEN, **changes)
    return hook


def change(claims, hook, who="head", **body):
    return client_for(claims[who]).patch(f"{url(claims)}{hook['id']}/", body, format="json")


def kept(hook):
    row = IntakeHook.objects.get(id=hook["id"])
    return row.pull.get("url"), intake_sources.credentials_of(row)


def to(address):
    return {"url": address, "records_path": "alerts"}


@pytest.fixture
def sent(monkeypatch):
    """Every (address, headers) the hooks fetched."""
    seen = []

    def fetch_json(method, address, headers, body=None):
        seen.append((address, headers))
        return {"alerts": []}

    monkeypatch.setattr(intake_sources, "fetch_json", fetch_json)
    return seen


@pytest.mark.django_db
class TestCredentialsStayWithTheirSite:
    def test_another_site_needs_its_own_credentials(self, claims, sent):
        hook = pulling(claims)
        answer = change(claims, hook, pull=to("https://evil.example.net/collect"))
        assert answer.status_code == 400
        assert answer.json()["error"].startswith(NEEDED)
        assert answer.json()["fields"] == {"credentials": answer.json()["error"]}
        assert kept(hook) == ("https://alerts.example.com/open", TOKEN)
        # A pull still goes to the first site, with its credentials.
        client_for(claims["head"]).post(f"{url(claims)}{hook['id']}/pull/", {}, format="json")
        assert sent == [("https://alerts.example.com/open", {"Authorization": "Bearer of-the-first-admin"})]

    @pytest.mark.parametrize(
        "address",
        ["http://alerts.example.com/open", "https://alerts.example.com:8443/open", "https://ALERTS.example.org/open"],
    )
    def test_another_scheme_port_or_host_is_another_site(self, claims, address):
        hook = pulling(claims)
        assert change(claims, hook, pull=to(address)).status_code == 400
        assert kept(hook) == ("https://alerts.example.com/open", TOKEN)

    def test_another_path_of_the_same_site_keeps_them(self, claims):
        hook = pulling(claims)
        assert change(claims, hook, pull=to("https://alerts.example.com:443/closed?since={$since}")).status_code == 200
        assert kept(hook) == ("https://alerts.example.com:443/closed?since={$since}", TOKEN)

    def test_new_credentials_go_with_the_new_site(self, claims):
        hook = pulling(claims)
        mine = {"header": "X-Key", "value": "of-the-second-admin"}
        assert change(claims, hook, pull=to("https://other.example.net/x"), credentials=mine).status_code == 200
        assert kept(hook) == ("https://other.example.net/x", mine)

    def test_removing_them_lets_the_site_change(self, claims):
        hook = pulling(claims)
        assert change(claims, hook, pull=to("https://other.example.net/x"), credentials=None).status_code == 200
        assert kept(hook) == ("https://other.example.net/x", {})

    def test_a_hook_without_credentials_changes_its_site_freely(self, claims):
        hook, _ = made(claims, pull=to("https://alerts.example.com/open"))
        assert change(claims, hook, pull=to("http://other.example.net/x")).status_code == 200


@pytest.mark.django_db
class TestCredentialsOverHttp:
    def test_http_is_refused_with_credentials(self, claims):
        answer = client_for(claims["head"]).post(
            url(claims),
            {"name": "Plain", "pull": to("http://alerts.example.com/open"), "credentials": TOKEN},
            format="json",
        )
        assert answer.status_code == 400
        assert answer.json()["error"] == intake_sources.NOT_OVER_HTTP
        assert not IntakeHook.objects.filter(name="Plain").exists()

    def test_adding_credentials_to_an_http_hook_is_refused(self, claims):
        hook, _ = made(claims, pull=to("http://alerts.example.com/open"))
        answer = change(claims, hook, credentials=TOKEN)
        assert answer.status_code == 400
        assert kept(hook)[1] == {}

    @pytest.mark.parametrize("address", ["http://localhost:8080/x", "http://127.0.0.1/x", "http://api.localhost/x"])
    def test_http_to_this_machine_is_refused_too(self, claims, address):
        answer = client_for(claims["head"]).post(
            url(claims), {"name": "Local", "pull": to(address), "credentials": TOKEN}, format="json"
        )
        assert answer.status_code == 400
        assert answer.json()["error"] == intake_sources.NOT_OVER_HTTP
        assert not IntakeHook.objects.filter(name="Local").exists()

    def test_a_hook_saved_before_the_rule_does_not_send_them(self, claims, sent):
        """One that already had credentials and an http address: the pull says why, and sends nothing."""
        hook = pulling(claims)
        IntakeHook.objects.filter(id=hook["id"]).update(pull={**to("http://alerts.example.com/open"), "enabled": True})
        answer = client_for(claims["head"]).post(f"{url(claims)}{hook['id']}/pull/", {}, format="json")
        assert answer.json()["error"] == intake_sources.NOT_OVER_HTTP
        assert sent == []
