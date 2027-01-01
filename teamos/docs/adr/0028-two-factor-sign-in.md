# 0028. Two-factor sign-in with an authenticator app

- Status: Accepted
- Date: 2026-12-23

## Context

The owner asked for a second step of TeamOS's own, as their other product has. Plane makes a session in about fifteen views, each its own way in.

## Options

- Check in each view that signs someone in: plain to read, but one view missed, or added by a new Plane version, is a way round it.
- Sign people in, and refuse everything until the code is given: every address of Plane's then has to be guarded.
- Hold the sign-in in `user_login()`, the one function in which every view makes its session.

For the code: an authenticator app, a code by email, or either.

## Decision

The third, with an authenticator app only. `two_factor.hold()`, called at the start of `user_login()`, makes no session for someone who still owes a code, and a middleware sends the browser to the page that asks for it.

- **No emailed code.** People already sign in with an emailed code, so a second one to the same mailbox adds nothing.
- **Off until God mode requires it.** Anyone may turn it on for themselves. While `TEAMOS_REQUIRE_TWO_FACTOR` is on, whoever has no app sets one up at their next sign-in.
- **Every sign-in provider of Plane's is asked too**: Google, GitHub, GitLab and Gitea.
- **Getting back in.** Ten recovery codes; a reset in God mode by another instance admin (an instance admin's: by the super admin only); a command on the server.
- Five wrong codes lock it for 15 minutes; a browser can be remembered for 30 days.
- The codes are worked out with Python's standard library. The QR code is drawn on the server with `segno` (BSD licence, no dependencies of its own), so the key goes to no other service.

## Consequences

- A new way in, of ours or of Plane's, is covered as long as it calls `user_login()`. A Plane merge that changes that function must keep the marked lines.
- While it is required, someone who knows the password of a person without an app can set up their own app first. Turn it on, and have people sign in soon after.
- API tokens and sessions that already exist are not asked.
- The secrets are encrypted with `SECRET_KEY`: if that changes, everyone's app must be reset.
