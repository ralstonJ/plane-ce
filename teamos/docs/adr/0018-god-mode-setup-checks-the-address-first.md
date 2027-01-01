# 0018. God mode's setup checks the address first, with an emailed code

- Status: Accepted; the emailed code is replaced by [0023](0023-super-admin-from-plane-env.md), which makes the super admin from `plane.env` and removes the send-code step. The address check stays.
- Date: 2026-12-15

## Context

Plane makes whoever first sends God mode's setup form the instance admin, and never checks the address they type. TeamOS already lets an installation name the only address that may do it (`TEAMOS_ADMIN_EMAIL`), which stops a stranger who reaches `/god-mode/` first. It does not prove that the person at the form owns that address: anyone who knows or guesses it can still take the installation. The owner wants both: only the named address, and only once it has proved it gets mail there.

## Decision

With `TEAMOS_ADMIN_EMAIL` set, the setup form also asks for a six-digit code, emailed to that address by **Send code** (`instance_setup.py`, through the marked line already in Plane's `InstanceAdminSignUpEndpoint.post`, and one marked block in Plane's setup form). Only the named address is sent one. A code lasts 10 minutes, a new one waits a minute and at most five are sent an hour, and five wrong codes discard it; only a keyed hash is kept, in Plane's cache. The code needs mail before God mode exists, so the mail settings go in `plane.env`, which Plane loads into God mode › Email the first time it starts. Left empty, `TEAMOS_ADMIN_EMAIL` keeps Plane's own way, with no code (the end-to-end installation keeps it empty).

## Consequences

- A new installation that sets `TEAMOS_ADMIN_EMAIL` must set the mail settings too, or nobody can set up God mode; Send code says so, and the api's log names `EMAIL_HOST`.
- The mail settings in `plane.env` only seed God mode › Email: after the first start, God mode changes them.
- Once the instance admin exists nothing of this runs: Plane refuses the form, and the form no longer asks for a code.
