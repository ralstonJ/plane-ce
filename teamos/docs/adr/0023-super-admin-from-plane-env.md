# 0023. The super admin is made from plane.env, and only they invite another instance admin

- Status: Accepted
- Date: 2026-12-16

## Context

TeamOS is run by a service provider for each company that uses it ([0006](0006-shared-with-other-companies.md)). Until now the one instance admin, the "super user", was whoever sent God mode's setup form, which [0018](0018-god-mode-setup-checks-the-address-first.md) limited to `TEAMOS_ADMIN_EMAIL` with a code emailed to it. The owner wants two kinds of instance admin:

- the service provider's, ready as soon as the installation starts, with no form to fill in;
- one for the company that uses the service, invited by the provider from the app, as everyone else is invited ([0022](0022-invitation-link-is-a-token.md)).

The invitation email already proves the invited person's address, so the setup form's emailed code adds nothing once the provider's account is made without the form.

## Options

- Keep the setup form for the provider, and add an invitation for the company's instance admin.
- Make the provider's account from `plane.env` at start, and let any instance admin invite another.
- Make the provider's account from `plane.env` at start, and let only the provider invite another instance admin, who can never remove the provider.

## Decision

The third.

- **Made at start.** `manage.py teamos_super_admin`, run by the api's entrypoint after `configure_instance`, reads `TEAMOS_ADMIN_EMAIL` and `TEAMOS_ADMIN_PASSWORD` (and `TEAMOS_ADMIN_FIRST_NAME` / `TEAMOS_ADMIN_LAST_NAME`, optional: the first name is otherwise the address before its @). It makes that account, with that password, the instance admin, and marks God mode as set up, so the setup form is never shown. An account already at that address is made the instance admin and keeps its password. The password is only the first one: a later start never changes it. With either setting missing, a setting that is not an address, or a password too weak by Plane's rule, it makes nothing and says why in the api's log; it never stops the api from starting. The password is never logged.
- **The super admin** is the instance admin at `TEAMOS_ADMIN_EMAIL`. Plane's Members settings label them "Super admin"; any other instance admin keeps "Instance admin".
- **Inviting an instance admin.** In Plane's invite form and in TeamOS's Add member form (`people/invite/`), on an address invited as Admin, the super admin alone has **Super user (instance admin)**. The invitation is kept as such (`teamos_instance_admin_invitation`), survives Resend, and makes whoever accepts it an Admin and an instance admin, from the link or from Plane's list of their invitations. Anyone else ticking it is refused (403), and so is a role other than Admin (400). Plane's own API that makes an instance admin (`POST /api/instances/admins/`) is the super admin's alone too.
- **Never removed.** Plane's API that removes an instance admin refuses the super admin's row. TeamOS already locks every instance admin's place in a workspace (members.py).
- **No setup code.** The send-code step of [0018](0018-god-mode-setup-checks-the-address-first.md) is removed. Its address check stays, for an installation where the super admin could not be made.

## Consequences

- A new installation is ready to sign in to as soon as it starts: no race to `/god-mode/`, and no mail needed before God mode exists.
- The password sits in `plane.env` until it is cleared. Whoever runs the installation should change it in the app after the first sign-in, and then clear it from `plane.env`.
- A company's instance admin has God mode, as the provider does: they can change mail and sign-in settings, but they cannot remove the provider, nor make another instance admin.
- Who the super admin is follows `TEAMOS_ADMIN_EMAIL`: changing it moves the label and the right to invite instance admins, though the earlier account stays an instance admin.
- Plane's invite form now sends Plane only the address in each invitation's own token: Plane encoded the whole row, which with the name and the tick overflows its column.
