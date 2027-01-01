# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""
How TeamOS sends email: through an SMTP server (Plane's way) or through Microsoft Graph.

Plane builds every email with Django's `get_connection(host=..., port=..., ...)` and never names a backend, so they all
use `settings.EMAIL_BACKEND`, which is `EmailBackend` below. It reads God mode's `EMAIL_PROVIDER` and hands the work to
Django's SMTP backend (`smtp`, the default) or to `GraphEmailBackend` (`graph`). None of Plane's senders change.

Graph sends with an Entra ID app registration (tenant, client and secret, client-credentials flow) that has the
`Mail.Send` application permission. The mail goes out from the mailbox in `EMAIL_FROM`. `EMAIL_HOST` holds
`GRAPH_HOST` so that Plane's checks for "is email set up?" (`bool(EMAIL_HOST)`) still answer yes.
"""

import base64
import os
import threading
import time
from email.utils import getaddresses, parseaddr
from mimetypes import guess_type

import requests
from django.core.mail.backends.base import BaseEmailBackend
from django.core.mail.backends.smtp import EmailBackend as SmtpEmailBackend

from plane.license.utils.instance_value import get_configuration_value

GRAPH_HOST = "graph.microsoft.com"
GRAPH_URL = f"https://{GRAPH_HOST}/v1.0"
TOKEN_URL = "https://login.microsoftonline.com/{tenant}/oauth2/v2.0/token"
SCOPE = f"https://{GRAPH_HOST}/.default"
TIMEOUT = 20  # seconds, for each call to Microsoft
# Graph takes a message of up to 4 MB in one sendMail call (base64 makes files a third bigger).
MAX_ATTACHMENTS_BYTES = 3 * 1024 * 1024

PROVIDER_SMTP = "smtp"
PROVIDER_GRAPH = "graph"

# God mode's email keys of ours, loaded from the environment the first time Plane starts (configure_instance), as
# Plane's own SMTP keys are. After that God mode changes them, not the environment.
graph_config_variables = [
    {
        "key": "EMAIL_PROVIDER",
        "value": os.environ.get("EMAIL_PROVIDER", PROVIDER_SMTP),
        "category": "SMTP",
        "is_encrypted": False,
    },
    {
        "key": "GRAPH_TENANT_ID",
        "value": os.environ.get("GRAPH_TENANT_ID", ""),
        "category": "SMTP",
        "is_encrypted": False,
    },
    {
        "key": "GRAPH_CLIENT_ID",
        "value": os.environ.get("GRAPH_CLIENT_ID", ""),
        "category": "SMTP",
        "is_encrypted": False,
    },
    {
        "key": "GRAPH_CLIENT_SECRET",
        "value": os.environ.get("GRAPH_CLIENT_SECRET", ""),
        "category": "SMTP",
        "is_encrypted": True,
    },
    {
        "key": "GRAPH_SECRET_EXPIRES_ON",
        "value": os.environ.get("GRAPH_SECRET_EXPIRES_ON", ""),
        "category": "SMTP",
        "is_encrypted": False,
    },
]

# The keys God mode's "turn email off" empties, beside Plane's own.
GRAPH_KEYS_CLEARED_ON_DISABLE = [
    "EMAIL_PROVIDER",
    "GRAPH_TENANT_ID",
    "GRAPH_CLIENT_ID",
    "GRAPH_CLIENT_SECRET",
    "GRAPH_SECRET_EXPIRES_ON",
]


class GraphMailError(Exception):
    """A send through Graph that failed, with the reason in words an instance admin can act on."""


def graph_settings():
    """(provider, tenant, client id, client secret), from God mode, or from the environment where Plane reads it."""
    provider, tenant, client_id, secret = get_configuration_value(
        [
            {"key": "EMAIL_PROVIDER", "default": os.environ.get("EMAIL_PROVIDER", PROVIDER_SMTP)},
            {"key": "GRAPH_TENANT_ID", "default": os.environ.get("GRAPH_TENANT_ID", "")},
            {"key": "GRAPH_CLIENT_ID", "default": os.environ.get("GRAPH_CLIENT_ID", "")},
            {"key": "GRAPH_CLIENT_SECRET", "default": os.environ.get("GRAPH_CLIENT_SECRET", "")},
        ]
    )
    return (provider or PROVIDER_SMTP).strip().lower(), (tenant or "").strip(), (client_id or "").strip(), secret or ""


class EmailBackend(BaseEmailBackend):
    """`settings.EMAIL_BACKEND`: sends with the provider God mode chose. Takes Plane's SMTP arguments as they are."""

    def __init__(self, fail_silently=False, **kwargs):
        super().__init__(fail_silently=fail_silently)
        provider, tenant, client_id, secret = graph_settings()
        if provider == PROVIDER_GRAPH:
            self.backend = GraphEmailBackend(
                tenant_id=tenant, client_id=client_id, client_secret=secret, fail_silently=fail_silently
            )
        else:
            self.backend = SmtpEmailBackend(fail_silently=fail_silently, **kwargs)

    def open(self):
        return self.backend.open()

    def close(self):
        return self.backend.close()

    def send_messages(self, email_messages):
        return self.backend.send_messages(email_messages)


# Tokens last about an hour; one per app registration, shared by every send in this process.
_tokens = {}
_tokens_lock = threading.Lock()


def _error_text(response):
    """Microsoft's own error code and message from a failed call, or the HTTP status if it sent none."""
    try:
        body = response.json()
    except ValueError:
        return "", f"HTTP {response.status_code}"
    error = body.get("error")
    if isinstance(error, dict):  # Graph: {"error": {"code", "message"}}
        return error.get("code", ""), error.get("message", "")
    # Entra ID: {"error": "invalid_client", "error_description": "AADSTS7000215: Invalid client secret ..."}
    return error or "", (body.get("error_description") or "").split("\r\n")[0]


class GraphEmailBackend(BaseEmailBackend):
    """Sends each message with Graph's sendMail, as the mailbox in its From address."""

    def __init__(self, tenant_id="", client_id="", client_secret="", fail_silently=False, **kwargs):
        super().__init__(fail_silently=fail_silently)
        self.tenant_id = tenant_id
        self.client_id = client_id
        self.client_secret = client_secret

    def send_messages(self, email_messages):
        sent = 0
        for message in email_messages:
            try:
                self._send(message)
                sent += 1
            except Exception:
                if not self.fail_silently:
                    raise
        return sent

    # -- token ---------------------------------------------------------------------------------------------------

    def _token(self):
        if not (self.tenant_id and self.client_id and self.client_secret):
            raise GraphMailError(
                "Microsoft 365 is not set up: fill in the tenant ID, the client ID and the client secret "
                "in God mode › Email."
            )
        key = (self.tenant_id, self.client_id, self.client_secret)
        with _tokens_lock:
            cached = _tokens.get(key)
            if cached and cached[1] > time.time() + 60:
                return cached[0]
        try:
            response = requests.post(
                TOKEN_URL.format(tenant=self.tenant_id),
                data={
                    "grant_type": "client_credentials",
                    "client_id": self.client_id,
                    "client_secret": self.client_secret,
                    "scope": SCOPE,
                },
                timeout=TIMEOUT,
            )
        except requests.RequestException as exc:
            raise GraphMailError(f"Could not reach Microsoft sign-in (login.microsoftonline.com): {exc}") from exc
        if response.status_code != 200:
            code, text = _error_text(response)
            raise GraphMailError(self._token_reason(code, text))
        body = response.json()
        token = body["access_token"]
        with _tokens_lock:
            _tokens[key] = (token, time.time() + int(body.get("expires_in", 3599)))
        return token

    @staticmethod
    def _token_reason(code, text):
        if "AADSTS7000215" in text or "AADSTS7000222" in text:
            return (
                "Microsoft refused the client secret: it is wrong or has expired. Make a new one in Entra ID › "
                "App registrations › Certificates & secrets, and paste its Value (not its ID)."
            )
        if "AADSTS700016" in text:
            return (
                "Microsoft has no app with this client ID in this tenant. Check the Application (client) ID "
                "and the Directory (tenant) ID."
            )
        if "AADSTS90002" in text or "AADSTS900023" in text:
            return "Microsoft has no tenant with this ID. Check the Directory (tenant) ID."
        return f"Microsoft sign-in refused the app ({code}): {text}"

    # -- message -------------------------------------------------------------------------------------------------

    def _send(self, message):
        if not message.recipients():
            return
        name, sender = parseaddr(message.from_email or "")
        if not sender or "@" not in sender:
            raise GraphMailError(
                "Set the sender's email address in God mode › Email to the Microsoft 365 mailbox "
                "that sends TeamOS mail."
            )
        token = self._token()
        try:
            response = requests.post(
                f"{GRAPH_URL}/users/{sender}/sendMail",
                json={"message": self._payload(message, name, sender), "saveToSentItems": False},
                headers={"Authorization": f"Bearer {token}"},
                timeout=TIMEOUT,
            )
        except requests.RequestException as exc:
            raise GraphMailError(f"Could not reach Microsoft Graph ({GRAPH_HOST}): {exc}") from exc
        if response.status_code == 401:
            # A token Microsoft no longer takes (the app was changed or its secret removed): forget it, so the next
            # send signs in again.
            with _tokens_lock:
                _tokens.pop((self.tenant_id, self.client_id, self.client_secret), None)
        if response.status_code != 202:
            code, text = _error_text(response)
            raise GraphMailError(self._send_reason(response.status_code, code, text, sender))

    @staticmethod
    def _send_reason(status, code, text, sender):
        if status == 403 or code == "ErrorAccessDenied":
            return (
                f"Microsoft refused to send as {sender}. Give the app the Application Mail.Send role for {sender} "
                "in Exchange Online (RBAC for Applications); a new role can take up to an hour to apply."
            )
        if status == 404 or code in ("ErrorInvalidUser", "MailboxNotEnabledForRESTAPI", "ResourceNotFound"):
            return (
                f"Microsoft 365 has no mailbox {sender} in this tenant. "
                "Set the sender's address to a user or shared mailbox there."
            )
        return f"Microsoft Graph refused the email ({code or status}): {text}"

    def _payload(self, message, name, sender):
        html = next(
            (content for content, mimetype in getattr(message, "alternatives", []) if mimetype == "text/html"), None
        )
        if html is None and message.content_subtype == "html":
            html = message.body
        payload = {
            "subject": message.subject,
            "body": {"contentType": "HTML", "content": html}
            if html is not None
            else {"contentType": "Text", "content": message.body},
            "from": {"emailAddress": {"address": sender, **({"name": name} if name else {})}},
            "toRecipients": _recipients(message.to),
        }
        if message.cc:
            payload["ccRecipients"] = _recipients(message.cc)
        if message.bcc:
            payload["bccRecipients"] = _recipients(message.bcc)
        if message.reply_to:
            payload["replyTo"] = _recipients(message.reply_to)
        attachments = _attachments(message)
        if attachments:
            payload["attachments"] = attachments
        return payload


def _recipients(addresses):
    return [
        {"emailAddress": {"address": address, **({"name": name} if name else {})}}
        for name, address in getaddresses(list(addresses))
        if address
    ]


def _attachments(message):
    files, total = [], 0
    for attachment in message.attachments:
        if not isinstance(attachment, tuple):  # a MIMEBase part: Plane attaches none of these
            raise GraphMailError("Microsoft Graph sending takes files attached by name only.")
        filename, content, mimetype = attachment
        data = content.encode() if isinstance(content, str) else content
        total += len(data)
        if total > MAX_ATTACHMENTS_BYTES:
            raise GraphMailError("The attachments are too big to send through Microsoft Graph (3 MB at most).")
        files.append(
            {
                "@odata.type": "#microsoft.graph.fileAttachment",
                "name": filename or "attachment",
                "contentType": mimetype or guess_type(filename or "")[0] or "application/octet-stream",
                "contentBytes": base64.b64encode(data).decode(),
            }
        )
    return files
