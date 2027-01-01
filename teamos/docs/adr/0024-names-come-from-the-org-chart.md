# 0024. A person's name comes from the org chart

- Status: Accepted
- Date: 2026-12-16

## Context

Since [0022](0022-invitation-link-is-a-token.md) the admin types a person's first and last name when inviting them, and their account takes it. Plane's profile settings still let everyone change their own first and last name, so the name the company gave someone could drift from the one in its org chart, and the two places could disagree. The owner wants the name to be the company's: workspace admins and members do not change their own, and a rename on a person's page under People is their name in Plane too.

## Options

- Hide the fields in Plane's profile settings only.
- Refuse a change of one's own name on Plane's user endpoint, show the fields read-only with the reason, and copy a rename in the chart to the person's login.
- Keep the name only in the chart and show it in Plane's place, which would mean changing every page of Plane's that shows a name.

## Decision

The second. Once an account has a first name, `PATCH /api/users/me/` refuses a change of the first or last name (`403`, `NAME_LOCKED`, with the reason) for anyone but the instance admin, who stays able to change their own as God mode's setup gave it. The rest of the profile still saves. An account with no first name yet (made before names were asked) gives itself one, as Plane's onboarding asks. A rename in the chart sets the person's login's first name to the name's first word and the last name to the rest.

## Consequences

- One name for a person across the chart and Plane, changed by whoever keeps the chart.
- Someone who wants another name asks whoever keeps the chart. The display name stays theirs to change.
- A name typed as one is split at its first space: a two-word first name lands partly in the last name, which only matters where Plane shows the two apart.
- Plane's own tests change names in profile settings, so `plane_tests.py` turns the rule off there.
