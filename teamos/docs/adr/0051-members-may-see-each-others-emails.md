# 0051. Members may see each other's email addresses

- Status: Accepted
- Date: 2026-12-31

## Context

[0016](0016-workspace-settings-are-the-super-users.md) took the email and the sign-in method out of what Plane's members list and member view give a member, and the docs went on to say that Plane shows members' emails only to workspace admins.

That was never true of all of Plane. A person's profile, a project's member view and the public API's member lists still give a member the email. An audit of the backend on 2026-12-31 listed this as a gap (its finding M3). Asked about it, the owner said that people of one workspace seeing each other's email addresses is not a problem.

## Options

- Close the gap: return the email to workspace admins and to the person themself only, in each of Plane's places (five, in marked lines), with a test over every one.
- Accept it: a member's email address is not kept from the other members.

## Decision

The second. An email address is not a secret inside a workspace: any member may see another member's.

- Nothing in the code changes. The Members page keeps showing a member the names and designations only, as 0016 decided: that is what the page shows, not a rule about who may know an address.
- The places that give a member the email are left as Plane wrote them.
- This replaces one point of 0016 only: "without the email or sign-in method" describes the Members page, and is no promise that a member cannot learn an address elsewhere.

## Consequences

- No marked lines in five more of Plane's files, and nothing to keep in step when Plane changes them.
- A review that finds a member reading another member's email has found nothing to fix. A guest reading one is the same, by the same reasoning; say so again if guests should be treated differently.
- Emails still go to nobody outside the workspace, and what the sign-in page tells someone who is not signed in is another matter ([0008](0008-sign-up-by-invitation-sign-in-by-code.md)).
