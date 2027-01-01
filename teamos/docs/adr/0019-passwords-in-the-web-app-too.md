# 0019. Passwords in the web app too, beside the emailed code

- Status: Accepted
- Date: 2026-12-15

## Context

[0008](0008-sign-up-by-invitation-sign-in-by-code.md) started each installation with sign-in by an emailed code only, and no password in the web app. People then had no "Forgot password" in the web app, because there was nothing to forget, and the owner wants one there, as God mode now has.

## Decision

A TeamOS installation starts with Plane's God mode › Authentication › "Passwords" on (`ENABLE_EMAIL_PASSWORD=1`), beside "Unique codes", and sign-up still by invitation only. Nothing of ours changes: Plane's email step sends an account without a password, and every new address, to the code, and an account with a password to its password form, with its own "Forgot your password?". 0008's checks stay: sign-up by invitation only, and codes for everyone while the instance admin turns passwords off.

## Consequences

- Everyone invited still signs in by code until they set a password (Profile › Security); a password is one more secret they may choose, reuse and forget, which is what 0008 avoided.
- Knowing an address and guessing its password is now enough to take an account that has one. Plane limits sign-in requests to ten a minute from one IP address.
- An installation already started keeps its setting: the instance admin turns "Passwords" on or off in God mode.
