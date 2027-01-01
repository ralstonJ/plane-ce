# 0020. Workspace admins place people: role, reporting role and manager

- Status: Accepted
- Date: 2026-12-15

## Context

[0009](0009-only-the-instance-admin-edits-the-org-chart.md) made the org chart the instance admin's alone, and AXX-92 then let the workspace's admins give a member a role (their designation), and nothing more. The owner wants the admins to also say who someone reports to: a reporting role of their own, and a manager chosen by hand ([0017](0017-a-manager-chosen-by-hand.md)).

## Decision

A workspace admin places people: they give or change someone's role, reporting role and chosen manager, when adding or inviting them and on someone already in the chart (People › a person › Change; Members › Add member). A change by an admin applies today. The structure (levels, departments, roles and their role map), a person's name, email and login, their start and end dates and planned moves stay the instance admin's. The chart's rules (a reporting role or a manager on a higher level, no deactivated role for anyone new) hold for an admin as they do for the instance admin. The server enforces it: an admin's change with anything more is refused with `403`.

## Consequences

- Admins can fix who reports to whom without asking the instance admin; the audit trail and each person's history say which admin made each change.
- The instance admin is no longer the only one who changes reporting lines; 0009 still holds for the structure and the rest of a person.
- Admins read the roles they place people in, but not what only the instance admin reads (people due to start or who left, everyone's email).
