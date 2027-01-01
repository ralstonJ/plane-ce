# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Email through SMTP or Microsoft Graph (plane/teamos/mail.py), as God mode › Email chooses."""

import base64
import json

import pytest
from django.core.mail import EmailMultiAlternatives, get_connection
from django.core.mail.backends.smtp import EmailBackend as SmtpEmailBackend
from django.core.management import call_command

from plane.license.models import InstanceConfiguration
from plane.license.utils.encryption import decrypt_data, encrypt_data
from plane.license.utils.instance_value import get_email_configuration
from plane.teamos import mail
from plane.teamos.mail import EmailBackend, GraphEmailBackend, GraphMailError

from .harbour import client_for, make_instance_admin, user

TENANT = "6f1c2b0e-9a1d-4c3b-8e2f-1d0a7c5e4b21"
CLIENT = "b3e9d4a7-2c51-4f08-9a6e-7c2d1e0f8a93"


class Reply:
    def __init__(self, status, body=None):
        self.status_code = status
        self._body = body

    def json(self):
        if self._body is None:
            raise ValueError("no body")
        return self._body


class Microsoft:
    """Stands in for login.microsoftonline.com and graph.microsoft.com, and keeps every call made to them."""

    def __init__(self, token=None, send=None):
        self.token = token or Reply(200, {"access_token": "token-1", "expires_in": 3599})
        self.send = send or Reply(202)
        self.calls = []

    def post(self, url, data=None, json=None, headers=None, timeout=None):
        self.calls.append({"url": url, "data": data, "json": json, "headers": headers})
        return self.token if "login.microsoftonline.com" in url else self.send

    def sends(self):
        return [c for c in self.calls if "graph.microsoft.com" in c["url"]]

    def sign_ins(self):
        return [c for c in self.calls if "login.microsoftonline.com" in c["url"]]


@pytest.fixture
def microsoft(monkeypatch):
    fake = Microsoft()
    monkeypatch.setattr(mail.requests, "post", fake.post)
    mail._tokens.clear()
    yield fake
    mail._tokens.clear()


def configure(**values):
    for key, value in values.items():
        encrypted = key == "GRAPH_CLIENT_SECRET"
        InstanceConfiguration.objects.update_or_create(
            key=key,
            defaults={
                "value": encrypt_data(value) if encrypted else value,
                "is_encrypted": encrypted,
                "category": "SMTP",
            },
        )


def graph(**overrides):
    return GraphEmailBackend(
        tenant_id=overrides.get("tenant_id", TENANT),
        client_id=overrides.get("client_id", CLIENT),
        client_secret=overrides.get("client_secret", "a-secret"),
        fail_silently=overrides.get("fail_silently", False),
    )


def message(connection, **kw):
    msg = EmailMultiAlternatives(
        subject=kw.get("subject", "You're invited"),
        body=kw.get("body", "Join us"),
        from_email=kw.get("from_email", "Harbour TeamOS <teamos@harbour.test>"),
        to=kw.get("to", ["Ada Lovelace <ada@harbour.test>"]),
        cc=kw.get("cc"),
        connection=connection,
    )
    if "html" in kw:
        msg.attach_alternative(kw["html"], "text/html")
    for attachment in kw.get("attachments", []):
        msg.attach(*attachment)
    return msg


@pytest.mark.django_db
class TestChoosingTheProvider:
    def test_smtp_by_default_with_plane_s_arguments(self):
        backend = EmailBackend(host="smtp.harbour.test", port=587, username="u", password="p", use_tls=True)
        assert isinstance(backend.backend, SmtpEmailBackend)
        assert (backend.backend.host, backend.backend.port, backend.backend.username) == ("smtp.harbour.test", 587, "u")

    def test_graph_when_god_mode_says_so(self):
        configure(EMAIL_PROVIDER="graph", GRAPH_TENANT_ID=TENANT, GRAPH_CLIENT_ID=CLIENT, GRAPH_CLIENT_SECRET="s3")
        backend = EmailBackend(host="graph.microsoft.com", port=587, username="", password="")
        assert isinstance(backend.backend, GraphEmailBackend)
        assert (backend.backend.tenant_id, backend.backend.client_id, backend.backend.client_secret) == (
            TENANT,
            CLIENT,
            "s3",
        )

    def test_plane_s_get_connection_uses_it(self, settings):
        settings.EMAIL_BACKEND = "plane.teamos.mail.EmailBackend"
        configure(EMAIL_PROVIDER="graph")
        assert isinstance(get_connection(host="graph.microsoft.com", port=587).backend, GraphEmailBackend)


@pytest.mark.django_db
class TestSendingThroughGraph:
    def test_html_message_goes_out_as_the_sender_s_mailbox(self, microsoft):
        sent = message(graph(), html="<p>Join us</p>", cc=["Grace <grace@harbour.test>"]).send()

        assert sent == 1
        [sign_in] = microsoft.sign_ins()
        assert sign_in["url"] == f"https://login.microsoftonline.com/{TENANT}/oauth2/v2.0/token"
        assert sign_in["data"]["grant_type"] == "client_credentials"
        assert sign_in["data"]["scope"] == "https://graph.microsoft.com/.default"
        [send] = microsoft.sends()
        assert send["url"] == "https://graph.microsoft.com/v1.0/users/teamos@harbour.test/sendMail"
        assert send["headers"] == {"Authorization": "Bearer token-1"}
        body = send["json"]
        assert body["saveToSentItems"] is False
        assert body["message"]["subject"] == "You're invited"
        assert body["message"]["body"] == {"contentType": "HTML", "content": "<p>Join us</p>"}
        assert body["message"]["from"] == {"emailAddress": {"address": "teamos@harbour.test", "name": "Harbour TeamOS"}}
        assert body["message"]["toRecipients"] == [
            {"emailAddress": {"address": "ada@harbour.test", "name": "Ada Lovelace"}}
        ]
        assert body["message"]["ccRecipients"] == [{"emailAddress": {"address": "grace@harbour.test", "name": "Grace"}}]

    def test_plain_text_and_a_bare_sender(self, microsoft):
        message(graph(), from_email="teamos@harbour.test", to=["ada@harbour.test"]).send()
        body = microsoft.sends()[0]["json"]["message"]
        assert body["body"] == {"contentType": "Text", "content": "Join us"}
        assert body["from"] == {"emailAddress": {"address": "teamos@harbour.test"}}
        assert body["toRecipients"] == [{"emailAddress": {"address": "ada@harbour.test"}}]

    def test_attachments_are_sent_as_files(self, microsoft):
        message(graph(), attachments=[("export.csv", "a,b\n1,2\n", "text/csv")]).send()
        [attachment] = microsoft.sends()[0]["json"]["message"]["attachments"]
        assert attachment["name"] == "export.csv"
        assert attachment["contentType"] == "text/csv"
        assert base64.b64decode(attachment["contentBytes"]) == b"a,b\n1,2\n"

    def test_too_big_attachments_are_refused_before_sending(self, microsoft):
        big = b"x" * (mail.MAX_ATTACHMENTS_BYTES + 1)
        with pytest.raises(GraphMailError, match="too big"):
            message(graph(), attachments=[("big.bin", big, "application/octet-stream")]).send()
        assert microsoft.sends() == []

    def test_one_sign_in_serves_many_messages(self, microsoft):
        backend = graph()
        backend.send_messages([message(backend), message(backend)])
        message(graph(), subject="Later").send()
        assert len(microsoft.sign_ins()) == 1
        assert len(microsoft.sends()) == 3

    def test_a_refused_token_is_forgotten(self, microsoft):
        microsoft.send = Reply(401, {"error": {"code": "InvalidAuthenticationToken", "message": "expired"}})
        with pytest.raises(GraphMailError):
            message(graph()).send()
        microsoft.send = Reply(202)
        message(graph()).send()
        assert len(microsoft.sign_ins()) == 2


@pytest.mark.django_db
class TestReasons:
    def test_missing_settings(self, microsoft):
        with pytest.raises(GraphMailError, match="not set up"):
            message(graph(client_secret="")).send()
        assert microsoft.calls == []

    def test_wrong_or_expired_secret(self, microsoft):
        microsoft.token = Reply(
            401, {"error": "invalid_client", "error_description": "AADSTS7000215: Invalid client secret provided."}
        )
        with pytest.raises(GraphMailError, match="wrong or has expired"):
            message(graph()).send()

    def test_unknown_app(self, microsoft):
        microsoft.token = Reply(400, {"error": "unauthorized_client", "error_description": "AADSTS700016: not found"})
        with pytest.raises(GraphMailError, match="no app with this client ID"):
            message(graph()).send()

    def test_no_permission_to_send_as_the_mailbox(self, microsoft):
        microsoft.send = Reply(403, {"error": {"code": "ErrorAccessDenied", "message": "Access is denied."}})
        with pytest.raises(GraphMailError, match="Mail.Send") as refused:
            message(graph()).send()
        assert "teamos@harbour.test" in str(refused.value)

    def test_no_such_mailbox(self, microsoft):
        microsoft.send = Reply(404, {"error": {"code": "ErrorInvalidUser", "message": "not found"}})
        with pytest.raises(GraphMailError, match="no mailbox teamos@harbour.test"):
            message(graph()).send()

    def test_no_sender_address(self, microsoft):
        with pytest.raises(GraphMailError, match="sender's email address"):
            message(graph(), from_email="TeamOS").send()

    def test_fail_silently_counts_nothing_sent(self, microsoft):
        microsoft.send = Reply(500)
        assert message(graph(fail_silently=True)).send(fail_silently=True) == 0


@pytest.mark.django_db
class TestGodMode:
    def test_configure_instance_loads_the_keys_from_the_environment(self, monkeypatch):
        InstanceConfiguration.objects.filter(key__in=mail.GRAPH_KEYS_CLEARED_ON_DISABLE).delete()
        monkeypatch.setenv("SECRET_KEY", "test-secret-key")
        monkeypatch.setattr(
            mail,
            "graph_config_variables",
            [
                {**item, "value": {"EMAIL_PROVIDER": "graph", "GRAPH_CLIENT_SECRET": "s3"}.get(item["key"], "")}
                for item in mail.graph_config_variables
            ],
        )
        from plane.utils import instance_config_variables as variables

        monkeypatch.setattr(
            "plane.license.management.commands.configure_instance.instance_config_variables",
            [*variables.core_config_variables, *mail.graph_config_variables],
        )
        call_command("configure_instance")
        rows = {
            row.key: row for row in InstanceConfiguration.objects.filter(key__in=mail.GRAPH_KEYS_CLEARED_ON_DISABLE)
        }
        assert set(rows) == set(mail.GRAPH_KEYS_CLEARED_ON_DISABLE)
        assert rows["EMAIL_PROVIDER"].value == "graph"
        assert rows["GRAPH_CLIENT_SECRET"].is_encrypted and decrypt_data(rows["GRAPH_CLIENT_SECRET"].value) == "s3"

    def test_seeded_keys_are_listed_for_configure_instance(self):
        from plane.utils.instance_config_variables import instance_config_variables

        keys = {item["key"] for item in instance_config_variables}
        assert set(mail.GRAPH_KEYS_CLEARED_ON_DISABLE) <= keys

    def test_test_email_shows_microsoft_s_reason(self, settings, microsoft):
        settings.EMAIL_BACKEND = "plane.teamos.mail.EmailBackend"
        configure(
            ENABLE_SMTP="1",
            EMAIL_PROVIDER="graph",
            EMAIL_HOST="graph.microsoft.com",
            EMAIL_PORT="587",
            EMAIL_FROM="teamos@harbour.test",
            GRAPH_TENANT_ID=TENANT,
            GRAPH_CLIENT_ID=CLIENT,
            GRAPH_CLIENT_SECRET="s3",
        )
        microsoft.send = Reply(403, {"error": {"code": "ErrorAccessDenied", "message": "Access is denied."}})
        admin = user("admin")
        make_instance_admin(admin)

        response = client_for(admin).post(
            "/api/instances/email-credentials-check/", {"receiver_email": "ada@harbour.test"}, format="json"
        )

        assert response.status_code == 400
        assert "Mail.Send" in json.loads(response.content)["error"]

    def test_turning_email_off_forgets_the_graph_app(self):
        configure(EMAIL_PROVIDER="graph", GRAPH_TENANT_ID=TENANT, GRAPH_CLIENT_ID=CLIENT, GRAPH_CLIENT_SECRET="s3")
        admin = user("admin")
        make_instance_admin(admin)

        response = client_for(admin).delete("/api/instances/configurations/disable-email-feature/")

        assert response.status_code == 200
        values = dict(
            InstanceConfiguration.objects.filter(key__in=mail.GRAPH_KEYS_CLEARED_ON_DISABLE).values_list("key", "value")
        )
        assert set(values.values()) == {""}
        assert mail.graph_settings()[0] == "smtp"

    def test_an_empty_port_after_turning_email_off_is_the_default(self, monkeypatch):
        """Turning email off blanks EMAIL_PORT; Microsoft 365 saved after it must not break senders' int(port)."""
        monkeypatch.delenv("EMAIL_PORT", raising=False)
        configure(EMAIL_PORT="587", EMAIL_HOST="smtp.harbour.test")
        admin = user("admin")
        make_instance_admin(admin)
        client_for(admin).delete("/api/instances/configurations/disable-email-feature/")
        configure(EMAIL_PROVIDER="graph", EMAIL_HOST="graph.microsoft.com", ENABLE_SMTP="1")
        assert InstanceConfiguration.objects.get(key="EMAIL_PORT").value == ""
        assert int(get_email_configuration()[3]) == 587
