# 0034. The Goals tab reads company goal, department, role, individual goal

- Status: Accepted
- Date: 2026-12-26
- Amends: [0032](0032-goals-in-three-levels-marked-from-work-items.md) (the named department goal is no longer a level people see) and [0033](0033-an-individual-goal-belongs-to-one-role.md) (deleting is added beside archiving)

## Context

[0032](0032-goals-in-three-levels-marked-from-work-items.md) put a named department goal between a company goal and its individual goals. Since [0033](0033-an-individual-goal-belongs-to-one-role.md) an individual goal belongs to one role, and a role is in one department, so the org chart already says which department a goal is for. The named level asked people to invent and maintain a name ("Network & standards") that told them less than the department's own name, and it hid the role, which is what they look for. Archiving was also the only way to get rid of a goal, so a goal entered by mistake stayed in the archived list for ever.

## Options

- **Keep the named department goal and add the role under it**: four levels to read, one of them invented.
- **Show the department and the role from the org chart**: company goal, department, role, individual goal. Nothing to name.
- **The table behind it**: drop `teamos_kpi_group` and point an individual goal at its company goal; or keep it as a link nobody sees. Dropping it means rewriting the roll-ups, the widgets and their tests for no change on screen.
- **Deleting**: archive only; or delete as well, for good.

## Decision

- **The Goals tab reads company goal › department › role › individual goal.** The department and the role are those of the org chart: a department is listed under a company goal when one of its roles has a goal there.
- **On screen the last level is called a "goal for the role"**, not an "individual goal": it is the goal of everyone who holds the role, not of one person. The pages, the refusals and the audit say "goal for the role", or "goal" where the role is named beside it. The records before this one, and the code, keep "individual goal".
- **An individual goal is added under a company goal, to a role** (`goal_id`, `role_id`). Nobody names a department goal or picks one.
- **The department goal stays in the database as the link** (`teamos_kpi_group`): the server puts a role's goal under the company goal's first department goal that is for the role's department, and makes one for that department when there is none. What was entered before keeps working, and no table changes.
- **An individual goal is archived or deleted.** Archived, it leaves its role's form, keeps its marks, shows in grey under its role, and can be restored. Deleted, it is gone for good with its marks, after the page asks; an archived goal can be deleted too. The audit keeps the name and how many marks went.
- **A company goal is removed once no individual goal is under it**, archived ones included; its department goals go with it.

## Consequences

- There is one less thing to name, and the tree matches the org chart.
- A goal can no longer be common to a department without a role: every individual goal is some role's.
- Department goals remain in the API (`groups`) and in the rows of a form (`group`), unused by the pages. If nothing comes to need them, a later change can drop the table.
- Deleting loses marks for good. The page says so and offers archiving in the same sentence.
