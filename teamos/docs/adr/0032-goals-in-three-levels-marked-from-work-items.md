# 0032. A goal has three levels, and an individual goal is marked by hand or from work items

- Status: Accepted
- Date: 2026-12-25
- Amends: [0030](0030-kpis-scored-by-the-line-manager.md) (a mark of 0, 1 or 2 in place of a percent; a goal may be marked from work items) and [0031](0031-company-goals-linked-to-work-items.md) (departments are on the department goal)

## Context

[0030](0030-kpis-scored-by-the-line-manager.md) made goals, groups and KPIs, a role's weighted form, and a percent typed by the line manager each quarter. [0031](0031-company-goals-linked-to-work-items.md) linked work items to a goal and put departments on it. In use, the page had four tabs and three words for nearly the same thing, and a company reads its goals as one chain: the company's goal, each department's part of it, and each person's part of that. Two more things did not fit:

- A percent asks for a precision nobody has. What a line manager decides is whether a goal was not met, met or exceeded.
- Some individual goals need no judgement: "tasks completed by their due date" is already in the work items. Typing it by hand is work, and it drifts from the data.

## Options

- **Connecting work items to a person's goal**: a pick on each work item (as a company goal has); or a rule on the goal that reads the project's own fields. A pick is one more thing to fill in on every work item, and imported work items would start with none.
- **Whose work item it is**: Plane's assignee only; or also a field that names the person. Imported work often has no assignee, only a text field with an email or a name.
- **The scale**: keep the percent beside the three marks, or only the marks.
- **Departments**: on the company goal (0031), or on the department goal.

## Decision

- **Three levels**, in the tables 0030 made: a company goal (`teamos_kpi_goal`), a department goal (`teamos_kpi_group`) and an individual goal (`teamos_kpi`). The words on screen and in refusals are those three; the tables and paths keep their names.
- **Departments are on the department goal** (`teamos_kpi_group_department`, in place of `teamos_goal_department`). With none it is common to every department. Two departments share a department goal by both being chosen on it. A company goal is the whole company's.
- **A mark is 0, 1 or 2**: not met, met, exceeded (`teamos_kpi_score.mark`, in place of `percent`). A total is the marks weighted, from 0 to 2: 1.5 or more is exceeded, 1 or more met, under 1 not met. Goals with no mark are left out and the rest weighted again, as before.
- **An individual goal is marked by hand or from work items.** By hand, the line manager chooses the mark and writes what was done. From work items, the goal carries a measure on one project: who a work item counts for (the assignee, everyone who has the goal, for a figure of the whole team such as "workshops reached by operations", or a field that names the person), which work items (conditions on the state group, a label, a module or a field), the date that puts one in a quarter, what is counted (a number, a percent completed, completed by the due date or matching a condition, an average of a number field, or the hours between two date-time fields), and where the goal is met and exceeded. Everything in a measure is a field of the company's own project: the code names no project and no field.
- **Completed by the due date leaves out what is not due yet.** A work item that is not completed and whose due date has not passed is neither on time nor late, so a quarter in progress is not marked down for work still ahead.
- **A measured goal is counted when it is read**, for any quarter, and stores nothing. Nobody marks it by hand, and a goal that becomes measured loses its marks given by hand.
- **Names are matched, never guessed.** A field's text is split into its pieces; each is matched to the org chart by email, then by full name, then by a first name only one person has. A piece that matches nobody is counted and shown as unmatched.
- **A figure counts every matching work item**, whoever reads it: it is a mark, as a hand mark is, read by the person, those above them and admins. The list of work items behind it is shown only to members of that project.
- **A company goal's status stays said by hand** (0031), and its linked work items and roles involved are unchanged. The Goals tab adds a roll-up: for each individual goal, how many people have each mark this quarter, counted and never named.

## Consequences

- The page has three tabs: Goals (the tree), Role forms and Results.
- The migration moves each goal's departments to its department goals and turns each percent into a mark: over 100 exceeded, 100 met, under 100 not met. The percent itself is not kept.
- Only individual goals carry a weight. A department goal and a company goal have no weight and no mark of their own.
- A measure reads one project and one "counts for". A goal across several projects is several individual goals.
- A measured mark moves when the work items move: a past quarter's mark changes if its work items are changed later.
- A name that matches nobody counts for nobody until the person is in the org chart or the field is corrected; the preview and the unmatched count show it.
- A dashboard's goal widgets show totals from 0 to 2 where they showed percents.
