# 0021. Members read projects, cycles and work items, and change a work item's status

- Status: Superseded by [0026](0026-members-follow-the-org-chart.md)
- Date: 2026-12-16

## Context

Plane lets a member of a workspace create projects, and a member of a project create and change its work items, cycles, modules, views, labels and states. TeamOS added the org chart's "Create tickets" and "Create projects", which every person had unless their role said no, and let anyone make their own dashboards. The owner wants members to add or change nothing in dashboards, cycles, projects and work items, but for changing a work item's status, and not to open a project's settings. A member still comments on a work item (and reacts and attaches files), as the owner confirmed.

TeamOS is shared with other companies ([0006](0006-shared-with-other-companies.md)), which may want Plane's own rights for their members.

## Options

- Hide the controls in the web app only.
- Refuse in each of Plane's views behind them, with a marked line each (several dozen).
- Refuse in the middleware of ours that already guards Plane's settings ([0016](0016-workspace-settings-are-the-super-users.md)), by the name of the URL Plane resolved, and hide in the web app what it refuses.

## Decision

The third, behind a workspace setting, `member_access`, whose default is that members only read ("Read, and change a work item's status"); "As Plane gives them" keeps Plane's rights and the org chart's. Only the super user changes it.

- **The server** (`member_guard.py`, asked by `settings_guard.SettingsGuard`): a member or guest of the workspace (below its admins) is refused, in the web app's API and the public API (by session, or by their API key), anything that creates, changes, archives or deletes a project or its settings (states, labels, estimates, members, invitations, publishing, Intake's settings), a cycle or which work items are in it, a module or a view of a project, and a work item: creating one (in a project, as a draft or in Intake), any field but its status, its sub-work items, relations, links, modules, dates, archiving and deleting. `403`, `error_code` `MEMBER_READ_ONLY`, with the reason. A `PATCH` of a work item that sends only its status (`state_id`, or `state` in the public API) passes, and Plane's own checks then apply. Comments, reactions, attachments, subscribing, one's own view settings and favourites, and leaving a project are left as Plane has them. Pages are too: a page is a document its members write together.
- **TeamOS** (`permissions.Access.reads_only`): such a member may not create tickets or projects whatever their role says (`sources` `plane_role`: "You may not create tickets: only an admin of the workspace does."), adds and changes no dashboard, their own included, and changes no field of a work item's template. TeamOS's own System user is not a person and keeps what it had.
- **The web app** (`teamos/components/permissions/`): one marked line in Plane's permission store (`allowPermissions`) refuses that member every project-level check that leaves guests out, which is how Plane asks before showing a control that changes something. The checks that are about seeing (Cycles and Modules in the project's navigation, Subscribe, the pages list) add `TEAMOS_READS`, and those about adding a project or a work item at the workspace level add `TEAMOS_WRITES`. The status pickers (the work item's page and peek, the list and board properties, the spreadsheet's State column) stay on for a member of the project. A project's settings show Plane's "not authorized" view, and Settings leaves the project's menus.

## Consequences

- Admins of the workspace create and change all work; members follow it, move it through its states, and talk about it in comments.
- The org chart's "Create tickets" and "Create projects", and assigning when making a task, matter only where `member_access` is "As Plane gives them"; with the default, an admin (who may do everything) makes every task and project.
- An admin of a project who is a member of the workspace is a reader too: the workspace role decides.
- A sender of work items through the public API needs an admin's key, or the setting changed ([api.md](../api.md)).
- A member drags no card between columns on a board, as the board is read-only for them; they change the status from the card's picker.
- The attachments list on a work item's page stays read-only for a member, although the server lets them attach files (in a comment, for example).
- The middleware reads one more row (the setting) for a request it guards, and only for one that changes something.
- Plane's own tests (`plane/tests`) are written for Plane's roles, so they run with the setting's default turned to "As Plane gives them" (`plane/teamos/plane_tests.py`, imported by one marked line in Plane's `conftest.py`). Our tests keep the real default.
