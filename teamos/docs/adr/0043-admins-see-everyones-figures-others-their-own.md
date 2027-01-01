# 0043. Admins see everyone's figures; anyone else their own

- Status: Accepted
- Date: 2026-12-29
- Amends: [0010](0010-dashboards-read-plane-live.md) (what a widget counts for a viewer); [0030](0030-kpis-scored-by-the-line-manager.md) and [0032](0032-goals-in-three-levels-marked-from-work-items.md) (who reads, marks and changes goals)

## Context

A dashboard counted, for each viewer, every work item they could open in Plane, so a member of a project saw the whole project's figures and each colleague's bar. On the KPIs page a line manager saw the roles under them, marked the people under them and changed goals, and every member read every role's form. The company wants one rule on these pages: whoever runs the installation or the workspace sees everyone; everybody else sees themself. One thing is kept from before: a line manager goes on reading and marking the people under them.

## Decision

- **Two kinds of viewer.** The instance admin and an admin of the workspace see everyone's (`Access.sees_everyone`). Anyone else sees their own. On the dashboards and the Work items page, where a person stands in the org chart gives them nothing: a line manager is treated as any other member. In KPIs a line manager reads and marks their people.
- **Dashboards.** For someone who sees their own, every widget counts only the work items assigned to them, among those they could open in Plane. A chart, a ranking or a table by assignee names only them, also when a work item is shared with someone else, and a team average is not given.
- **KPIs.** Someone who sees their own gets the company and department goals, the goals of the role they hold, the goals that are theirs alone, and their own marks. They change no goal and mark nobody. The instance admin and the workspace's admins see every role's form and every person's marks, change goals at every level and mark everyone. The Role forms tab is shown to them alone. A line manager, anyone with people under them in the org chart today, also sees the roles directly under them with their goals, and reads and marks everyone under them, as [0030](0030-kpis-scored-by-the-line-manager.md) had it; they change no goal and no form.
- **Work items.** The first time someone who sees their own opens a project's work items, Plane's filter for them is set to "assigned to them". It is a start: they change or clear it as any filter, and it is not set again (`teamos_starting_filter` keeps that it was done). An admin starts with no filter. A person who has a filter already keeps it, and so does a guest of a project that shows guests only what they made.
- The rule is in one place for each: `widgets.counted_work_items()` and `assignments()` for the dashboards, `kpis.Seat` for the goals, `work_item_filters.start()` for the filter.

## Consequences

- A dashboard shared with a project shows each member their own figures, and an admin the project's.
- A line manager who is no admin still reads and marks the people under them, and no longer adds or changes a goal, a person's own goal or a role's form: those are the admins'. On a dashboard their work item figures are their own, like any member's; the goal widgets count the people whose marks they may read.
- The instance admin now reads, marks and changes goals in every workspace of the installation, as they already kept its org chart.
- The marks counted on the Goals tab ("2 met, 1 not met") count only the people whose marks the viewer may read: a line manager's people and themself, or the viewer alone.
- The filter is the member's to remove, so the Work items page hides nothing: Plane's own permissions still decide what a person can open. Cycles, modules, saved views and the workspace's views keep Plane's filters.
