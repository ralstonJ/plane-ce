# 0022. The invitation link is a token, and it sets up the account without a code or a name

- Status: Accepted
- Date: 2026-12-16

## Context

Plane mails an invitation as `/workspace-invitations/?invitation_id=<id>&slug=<workspace>&token=<jwt>`.

- The id alone opens Plane's public page about the invitation, which tells anyone holding it the invited address, the workspace and who invited them. Ids also show in the admins' screens, the API and logs.
- The token is a signed JWT whose content anyone can decode: the address and the role. It is kept as it is on the invitation, and the email's whole text, link included, is kept too.
- Someone new had to ask the sign-in page for an emailed code to make an account, although the invitation email had already proved the address. The owner found that step redundant.
- With Passwords on ([0019](0019-passwords-in-the-web-app-too.md)), Plane's `POST /auth/sign-up/` makes an account for any invited address with a password and no proof that its maker reads the mailbox. That account then sees and accepts the invitation. [0008](0008-sign-up-by-invitation-sign-in-by-code.md)'s rule rested on the code, which this way skips.

The owner's lead asked for a link that is a token and nothing else. Products that are invite-only (Slack, Atlassian and others) treat the invitation link as the proof of the address and ask a new person only for a name and a password.

## Options

- Keep Plane's link and close only the password sign-up.
- Keep the emailed code for new people, and make the link a token.
- Make the link a token that is the proof of the address: someone new sets up their account on its page, with no code, and a new account can be made in no other way.

## Decision

The third. The link is `/invite/<token>`: 32 random bytes, kept only as a SHA-256 hash in `teamos_invitation_link`, one row per invitation, replaced each time the invitation is mailed. It works for one invitation, until it expires (7 days), once; resending or cancelling the invitation ends it. Its page shows the invitation only to whoever holds the token, and:

- someone new gives only a password, while Passwords are on; the name is the one the admin typed when inviting (Plane's Invite form asks a first and last name for each address, and refuses an address without a first name), so neither this page nor Plane's "Create your profile" step asks for it; the account is made with Plane's own adapter, signed in, and joins the workspace in the same step;
- an address with an account signs in as ever and comes back to join with one click, as that address only;
- someone signed in as another address is asked to sign out.

Plane's sign-up check refuses a new account made without the link, whatever the way (password, code, identity provider), while sign-up is by invitation only, and the email step tells an invited new address to open the link instead of mailing it a code. Plane's id link and the Members page's Copy link, which built it, are switched off; the email's text is no longer kept.

## Consequences

- One step less for someone new, and no back door: the only proof of an address is still its mailbox, as with a code or "Forgot password".
- A forwarded link lets whoever holds it set up the account before its owner; the owner finds the invitation used, and takes the account back with "Forgot password". The link is short-lived and works once.
- An admin can no longer copy a link to send by hand: TeamOS has no link to show, only its hash. Resend sends a new one by email.
- The admin, not the person, chooses the name at first; the person changes it in their profile settings. An invitation sent without a name (before this change, or by Plane's API) asks for it on the link's page.
- Links mailed before this change stop working: Plane's old page says so, and Resend sends a new one.
- The token is in the email and nowhere else we write: the page sends it to the API in the JSON body, never in the API's address, so access logs and Plane's request log, which write every address, never hold it. The page's own address (`/invite/<token>`) is still requested from the web server when the link is opened.
- Plane's own join view, its expiry and "gone" checks stay in their marked lines, unreachable while the old link is switched off; the reasons are shared with the new page (`invitations.gone_reason`).
