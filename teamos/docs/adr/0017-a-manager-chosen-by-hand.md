# 0017. A manager can be chosen by hand, anyone on a higher level

- Status: Accepted
- Date: 2026-12-15

## Context

A person's manager came from roles only: the role they report to (their role's place in the role map, or a reporting role of their own), and whoever holds it. When that role has several holders, two team leads for example, the first one found was the manager, and nothing said which of them a given person reports to. The owner wants to put a person under a particular person.

Two ways were weighed: pick one of the holders of the role they report to, which keeps the manager in step with the role map; or pick anyone above them, in any role or department. The owner chose anyone above them.

## Decision

A person may have a manager chosen by hand (`teamos_person.reports_to_person`): anyone in the org chart today on a higher level than the person's role, never themself. While that holds, the chosen manager is their manager everywhere a manager is used (the profile, direct reports, the reporting line, task escalation and notices: `RoleMap.manager_of` and `People.manager_of`); it overrides the role map and a reporting role of their own. Only the instance admin, who alone edits the chart, sets it, on the People dialog's "Manager". Each change is written to the audit trail.

When the chosen manager is no longer in the chart above them (they leave, or move to a level that is not higher), the person follows the role map again, without anyone having to clear it; the choice stays stored, and holds again if they come back above them.

## Consequences

- A team with two leads can be split between them, and a person can report across departments.
- A person's manager can differ from what the role map shows; the reporting line still lists the roles above them, and the profile names the chosen manager.
- Who sees whom (visibility by department) is unchanged: it follows departments, not managers.
- A change of manager applies at once; it is not a planned move with a date.
