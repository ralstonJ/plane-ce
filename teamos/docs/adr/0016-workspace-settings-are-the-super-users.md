# 0016. Workspace settings, but Members, are the super user's; invitations are the admins'

- Status: Accepted; "a member does not see emails" superseded by [0051](0051-members-may-see-each-others-emails.md)
- Date: 2026-12-15

## Context

The instance admin is the company's super user: only they make someone an admin or change anyone's role ([backend.md](../backend.md#the-instance-admins-place)). Plane gives every admin of a workspace all of its settings: General (the name, the time zone, the company's industry and working week, deleting the workspace), Webhooks, Exports and Members. The owner wants the other admins to look after people and nothing else, and set out who does what on the Members page:

| Action                                         | Super user | Admin                           | Member                       |
| ---------------------------------------------- | ---------- | ------------------------------- | ---------------------------- |
| See the members list                           | Yes        | Yes                             | Yes (names and designations) |
| Invite members                                 | Yes        | Yes                             | No                           |
| Invite, promote, demote or deactivate an admin | Yes        | No                              | No                           |
| Resend or cancel an invite                     | Yes        | Yes                             | No                           |
| Deactivate or reactivate a member              | Yes        | Yes (not admins or super users) | No                           |

Plane lets a member (not a guest) invite, change and cancel invitations, and sends members every member's email and sign-in method.

## Options

- Hide the other settings from those admins in the web app only.
- Refuse them on the server too, in marked lines in each of Plane's views behind them (about a dozen).
- Refuse them on the server in one middleware of ours, by the name of the URL Plane resolved, listed in Plane's settings with one marked line.

## Decision

The third, with the web app hiding what the server refuses (`settings_guard.py`, `teamos/components/settings/access.ts`):

- **An admin who is not the super user sees Members only** under workspace settings. The sidebar shows nothing else, the other pages show Plane's "not authorized" view, and the General page they land on from "Settings" sends them to Members. The server refuses them changing or deleting the workspace, webhooks and exports (`403`, `SUPER_USER_ONLY`, with the reason), and the industry and working week (`super_user_only`).
- **Only an admin invites**, or changes or cancels an invitation; a member is refused (`403`, `ADMIN_ONLY`), and reading the list answers them with none, since Plane's Members page reads it for every reader.
- **A member sees names and designations**: Plane's members list and member view give a member each one's names, role, whether they are active and when they joined, without the email or sign-in method (`members.member_fields()`), and the Members page shows them Full name, Display name and Designation only.
- The rest of the table was already so ([backend.md](../backend.md#the-instance-admins-place)).

## Consequences

- An admin who is not the super user cannot rename the workspace, change its time zone, industry or working week, manage webhooks, export work items or delete the workspace; the super user does.
- Members and guests keep Plane's own settings pages: a member still opens General (to read) and Exports, as Plane allows, while an admin who is not the super user does not. The owner asked about admins only; restricting members too is one more line in `access.ts` and `settings_guard.py`.
- A middleware sees every request: it does nothing unless the URL is one of the four it knows, and then reads one membership row.
- A test signs in with a session (`force_login`) to reach it, since the middleware reads the session's user, as the web app sends it.
