# 0025. Email can go through Microsoft 365 with Microsoft Graph, beside SMTP

- Status: Accepted
- Date: 2026-12-16

## Context

Plane sends every email (invitations, sign-in codes, notifications, password resets) over SMTP with a username and password, set in God mode › Email. A company on Microsoft 365 would use `smtp.office365.com`, but Microsoft is retiring password sign-in for SMTP in Exchange Online, and many tenants already turn SMTP AUTH off or require MFA. Django's SMTP backend cannot sign in with OAuth. The team lead asked for Microsoft Graph.

## Options

- SMTP to `smtp.office365.com` with a password: no code, but it stops working when Microsoft ends basic auth, and needs SMTP AUTH turned on and MFA excluded for the mailbox.
- An Exchange Online relay connector by IP: no code, but it needs a fixed public IP and a connector per installation.
- Microsoft Graph `sendMail` with an Entra ID app (client credentials and `Mail.Send`): Microsoft's supported way for an app to send, needing a small backend of ours.

## Decision

The third, beside SMTP rather than instead of it, since TeamOS is shared with companies on other mail systems ([0006](0006-shared-with-other-companies.md)).

- `settings.EMAIL_BACKEND` is `plane.teamos.mail.EmailBackend`, which reads God mode's `EMAIL_PROVIDER` and sends with Django's SMTP backend (`smtp`, the default) or with `GraphEmailBackend` (`graph`). Plane's senders all call `get_connection()` without naming a backend, so none of them changes.
- The Graph settings are God mode settings like Plane's (`GRAPH_TENANT_ID`, `GRAPH_CLIENT_ID`, `GRAPH_CLIENT_SECRET` encrypted, `GRAPH_SECRET_EXPIRES_ON`), loaded from `plane.env` on the first start. The mailbox that sends is `EMAIL_FROM`, and `EMAIL_HOST` holds `graph.microsoft.com` so that Plane's "is email set up?" checks keep working.
- God mode › Email asks which to use; Plane's SMTP form is kept as it is. A failed Graph send shows Microsoft's reason in words (CONTRIBUTING rule 6).

## Consequences

- No SMTP password for Microsoft 365, and nothing breaks when Microsoft ends basic auth for SMTP.
- The client secret expires (at most two years in Entra ID): email stops until a new one is pasted in God mode. God mode warns 30 days before the date it is given.
- `Mail.Send` granted in Entra ID covers every mailbox in the tenant, and RBAC for Applications cannot narrow it (the two add up). So the app gets `Application Mail.Send` from Exchange RBAC for Applications, scoped to the sending mailbox, and no Entra grant; the docs and the page say so.
- Graph takes about 4 MB per email, so attachments are limited to 3 MB in all.
