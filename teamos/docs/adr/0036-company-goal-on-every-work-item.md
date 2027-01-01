# 0036. Every work item has the field Company goal

- Status: Accepted
- Date: 2026-12-26
- Amends: [0031](0031-company-goals-linked-to-work-items.md) (where the link shows)

## Context

[0031](0031-company-goals-linked-to-work-items.md) linked a work item to a company goal, but the select showed only on the work item's page, under the template fields, and not at all while the company had no open goal. People did not find it, and a table of work items could not show or sort by the goal.

## Decision

- **Company goal is a field of every work item**, in every project, with or without a template. It is the first of "Fields" in the work item's properties, and it is always there: "None" alone while the company has no open goal.
- **Its choices are the company's open goals**, the ones the KPIs page keeps. Nobody keeps a second list, and a company sets up nothing for the field to appear.
- **It is a column of every project's table**, named "Company goal", before the template fields. It is the one column shown until a person chooses their columns, and its heading sorts by the goal's name, the work items without a goal last. A row's cell changes the goal in place, with the same choices as the work item's page.
- **It stays a link of our own** (`teamos_goal_work_item`), not a template field with copied options: renaming a goal renames it everywhere, and Plane's tables are not changed.
- **It is not required.** A work item is saved without a goal, so a hook or an import that knows no goal is not refused.

## Consequences

- A project with no template now has one TeamOS column in its table.
- A person who had already chosen their columns keeps their choice and ticks "Company goal" to add it.
- The new work item form has "Company goal" too, in every project, sent with Plane's create request as `teamos.goal_id`; a goal that is gone or no longer open is refused with the reason. A work item made by a hook starts with no goal and is given one on its page.
- On the work item's page the field is a plain select, as the other choice fields are.
