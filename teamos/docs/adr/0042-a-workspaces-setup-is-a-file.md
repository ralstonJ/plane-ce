# 0042. A workspace's setup can be kept as a file

- Status: Accepted
- Date: 2026-12-27

## Context

What a company sets up (its fields, work item templates, dashboards and hooks) is rows in the database. Emptying the database, or standing up a second installation, lost all of it: only a full database backup kept it, together with every record. Nothing of it can live in the code, which belongs to no company ([0006](0006-shared-with-other-companies.md)).

## Decision

- **`manage.py teamos_setup export --workspace <slug>` writes the setup as one JSON document**, and `import` adds it to a workspace (`setup_file.py`). It holds the org structure without its people (departments, levels, roles), the goals without their marks (company goals, department goals, every quarter's goals of a role with their weights), the projects the setup is about (with their states, and the labels the templates use), the workspace's fields, each project's work item templates and hooks, and every dashboard with its widgets.
- **It holds no record and no secret**: no work item, person or mark; of a hook, neither its secret nor its signing key nor its credentials.
- **Things are named, not numbered**: a project by its identifier, a field by its key, a state, label and role by name, a person by email. The one id kept is a hook's, because its address is made of it.
- **The import only adds.** What is there already (a project by identifier, a field by key, a template or hook by name in its project, a dashboard by name among the importer's) is left as it is, so the import can be run again.
- **Each thing is made as its page makes it**, with the same checks and audit trail, by an admin of the workspace (the owner, or `--as <email>`). One that cannot be made is left out, and the answer says which and why.

- **The pages export and import their own part** of the same file: a project's States page, Templates page and Hooks page, and a dashboard. A project's page imports into that project, whichever project the file came from, so a template or a hook can be taken from one project to another. Whoever may add the thing on that page may import it.

A project's states can be exported and imported by themselves (added 28 December 2026). States came only inside a project of the whole file, read by the command, so a project made by hand got another project's states one at a time on Plane's States page; a hook that names states the project lacks refuses those records until they are there. The file can now hold `states`, each naming its project, and Plane's States page has the two buttons. Like every import it only adds: a state by name, after the project's own, never replacing its default. It is the one kind of Plane's own that a page imports, and it is written as the whole file's import writes a project's states.

## Consequences

- An imported hook keeps its address and gets a secret nobody was shown: an admin replaces it on the Hooks page and gives the sender the new one. A hook that had a signing key or credentials comes back paused until they are given again.
- Every imported dashboard belongs to the person the import ran as, whoever owned it before.
- A widget that names something the file does not carry (a goal, a role of a KPI) is left out with its reason.
- A template's fixed assignees and assignee roles come back only where the same people and roles are there.
- People, who holds which role, a goal of one person and every mark are records: they are not in the file.
- An imported goal is put on its role's form only where the role has none of that quarter; a form that is there is never changed.
- The records still need a database backup.
