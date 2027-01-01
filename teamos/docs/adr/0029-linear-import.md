# 0029. A Linear team is imported as one project, from the project's settings or by a command, and can be imported again

- Status: Accepted
- Date: 2026-12-23

## Context

A company that moves from Linear wants its history here: work items, cycles, projects, comments, documents and files. A Linear team shares its cycles between all its projects, while a cycle here belongs to one project. Inbound webhooks ([ADR 0013](0013-one-way-in-for-outside-sources.md)) make work items from a source that goes on sending them; they make no cycles, modules, comments or pages, and tell people about each work item.

## Options

- A pull adapter for Linear in the inbound webhooks
- An import page for admins
- A management command
- A page in a project's settings, over the same code as the command

## Decision

`manage.py teamos_import_linear` copies one Linear team into one project: Linear's projects become modules, so each cycle stays whole and each work item keeps its number. Every row keeps Linear's id in Plane's `external_source` and `external_id`, so the command can be run again until the company stops using Linear. The later edit wins, unless `--overwrite` says Linear's does; a row deleted here stays deleted, and nothing is deleted here because it is gone from Linear.

The import writes with Plane's models, not through Plane's activity task as our other changes do: it is history, and hundreds of notifications, webhooks and task rules about work long finished would be wrong. It adds the "created" line to each work item's history itself, and one row to the audit trail. It also adds a line for each time an issue was put in a cycle, moved or taken out, dated as in Linear (added 27 December 2026), so that what counts a sprint reads when a work item joined it from one place, for a cycle run in Linear and one run here.

"Import from Linear" in a project's settings runs the same code into the project that is open, so any admin of a project with a Linear API key can do it, without access to the server. It is in the project's settings, not the workspace's, because that is where a project's admin already sets up what comes into it (templates, hooks), and because the project to import into is then the one in front of them. The project keeps its name, identifier and work items, and is tied to the team by its first import. The import runs in Plane's worker, since a large team takes minutes, and a preview is the import itself, rolled back.

The same page unties a project from its team (added 28 December 2026). A team first imported into a project that holds other work could not be moved to a project of its own: the tie was only on the project's row, with nothing on a page to take it away. Untying empties the tie and nothing else. What the import made stays, since deleting it is the admin's to decide and Plane's screens do it; an import that asked whether to make a second copy was left out, because one team in two tied projects would leave the command no single project to import again into.

## Consequences

- The command needs access to the server; the page does not. Either way the Linear API key is asked for each time. The command never stores it; the page's is kept encrypted only while its run waits and works, since the worker needs it, and emptied when the run ends.
- Into a project that has work items, an issue whose number is taken gets another, and the identifier is the project's, not the team's key: to keep Linear's keys, import into a new project made with the team's key as its identifier.
- A project holds one Linear team, and a team is in one project, so importing again finds what was made. An admin who unties a project gives that up for it: the team can then be in another project too, as a second copy, and another team can come into the untied one, among the first one's work items.
- Linear has things with no place here: a milestone becomes a label, a project's updates a page. The rest of an issue's history (its changes of state, assignee and the like), reactions, initiatives, custom views, and comments on projects and documents are not copied.
- Someone without a login in the workspace cannot be an assignee or an author: the command names them, and a run with `--overwrite` after they join puts them in place.
- `markdown-it-py` is a new dependency: Linear's texts are Markdown, Plane's are HTML.
