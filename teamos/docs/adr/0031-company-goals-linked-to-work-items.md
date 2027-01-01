# 0031. A company goal is linked to work items, and a person says whether it was achieved

- Status: Accepted
- Date: 2026-12-25
- Amends: [0030](0030-kpis-scored-by-the-line-manager.md) (a goal is more than the label of a KPI group)
- Amended by: [0032](0032-goals-in-three-levels-marked-from-work-items.md) (three levels; marks of 0, 1 or 2, by hand or from work items)

## Context

[0030](0030-kpis-scored-by-the-line-manager.md) gave a company goals, but only as names that KPI groups are labelled with. A company also wants to know, for each goal, whether it was achieved and which roles did the work. The work is already in Plane, as work items with assignees and a creator, and the roles are in the org chart.

## Options

- **What is linked**: a work item, a module, or a whole project. A project is too coarse (one project holds the work of many goals) and a module exists only where a company uses modules.
- **Achieved**: by itself, once every linked work item is completed; a target number; or said by a person, with the work items showing how far it is.
- **The goals**: a second list beside the KPI goals, or the same rows.

## Decision

- A goal is the row KPI groups are labelled with (`teamos_kpi_goal`), which gains a description, a target date and a status: `open`, `achieved` or `missed`, with a note, who said so and when.
- **A work item is linked to at most one goal**, by a row of our own (`teamos_goal_work_item`). Plane's tables are not changed, and nothing is copied.
- **A goal is common or shared with departments** (`teamos_goal_department`). With no department it is every department's; with some, its KPIs are offered only to the roles of those departments. The departments are chosen on the goal, not on each KPI, so a KPI follows its group's goal and one edit shares a goal's KPIs with another department. A KPI already on a role's form stays when its goal is later shared elsewhere. ([0032](0032-goals-in-three-levels-marked-from-work-items.md) moved the departments to the department goal.)
- **Progress** is counted when it is shown, for whoever is looking, by the dashboards' rule ([0010](0010-dashboards-read-plane-live.md)): of the goal's linked work items that are not cancelled, how many are completed. A linked work item the viewer could not open in Plane is counted as hidden, never named.
- **Achieved is said by hand.** A line manager or an admin of the workspace marks the goal achieved or missed, with a note. Nothing marks it by itself: a goal can be met with work left open, or missed with every work item completed.
- **The roles involved** are the org chart roles of the people the goal's work items are assigned to and of whoever created them. A work item counts once for a role. People who are not in the org chart are one row.
- **Who.** A line manager or an admin adds and changes goals and their status. Whoever may change a work item's fields links it to a goal or takes it off.

## Consequences

- A goal shows two things side by side: the work done for it and the KPI groups that serve it.
- The roles are those people hold today: someone who has changed role since counts under the new one.
- A goal with linked work items, like one that labels a group, is not removed until they are taken off.
- A module or a project is not linked to a goal, and work items are linked one at a time; imported work items start with no goal.
- Linking and unlinking a work item, a change to a goal and a change of its status are in the audit trail.
