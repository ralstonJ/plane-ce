# 0026. Members create and change work as the org chart allows, in every workspace

- Status: Accepted
- Date: 2026-12-22

## Context

[0021](0021-members-read-and-change-a-status.md) let members only read and change a work item's status, behind a workspace setting, "What members change" (`member_access`), with that as its default. In use, the default overrode the org chart without saying so there: a level set to "Create projects: Yes" still could not create one, because its people were members of the workspace. The owner wants the org chart to decide, always, and no option to choose otherwise.

## Options

- Keep the setting and change its default to "As Plane gives them": the choice, and the surprise, stay.
- Remove the setting, and with it all the code of 0021: the marked lines in some seventeen of Plane's files too.
- Remove the setting, and switch the rule off in one place in the code.

## Decision

The third. There is no `member_access` setting. `workspace_settings.MEMBERS_ONLY_READ` is `False`, so a member has Plane's rights and what their role on the org chart gives them ("Create tickets", "Create projects", assigning), as "As Plane gives them" did. A choice stored earlier is ignored.

## Consequences

- "Create projects: No" and "Create tickets: No" on a level or a role are what stop a member. Not set means yes, and so does not being on the chart.
- What a member changes in a project follows Plane's role in that project.
- `reads_only` in `GET …/me/` is always `false`. The code of 0021 (`member_guard.py`, `teamos/components/permissions/`) stays, switched off and tested with the constant turned on; it can be removed if nobody wants it back.
