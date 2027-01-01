# 0047. What a dashboard for a role needs

- Status: Accepted
- Date: 2026-12-29
- Amends: [0043](0043-admins-see-everyones-figures-others-their-own.md) (a dashboard may count everyone's work items for its viewers); [0046](0046-widgets-count-the-companys-own-fields.md) (dates may be asked, not only whether they have a value)

## Context

Dashboards made for a role (who approves, who pays, who chases documents) came out as many small numbers, most of them 0. A number cannot say which work items to act on first, a document that has expired was counted only when someone marked it so by hand, a person who is no admin was counted nothing but their own work items, and every widget showed Edit and Remove to whoever could change it.

## Decision

- **A condition asks where a date falls from today**: before today or not, in the next so many days, or further away. A work item with no date is not past it. Days are the workspace's own. All of a widget's conditions must be met, or one is enough; a widget takes ten.
- **A new kind, the Checklist, counts several choice fields side by side.** A row is a choice field, with the date field beside it when it has one. A column counts the work items where the field has no value, has one of the options chosen, or where the date is past or near. No value is a thing to count, not a 0. A work item past its date is in the column of the past ones only. A field a column does not ask of shows a dash.
- **A work item misses only what its template asks for.** A template puts its labels on the work items it makes, so one that carries all the labels of a template is held to that template's fields. One that matches no template with labels is held to every row.
- **The Work item list shows the columns chosen**: the company's fields, what Plane keeps, how many days the work item has been in its state (from Plane's record of state changes), and what is outstanding on it, by the Checklist's own rule. It may be ordered by the longest in its state or by a date field.
- **A Number may have a target and may be red unless it is 0.** The bar chart counts by label, and the parts of a split bar may be renamed.
- **An admin may let one dashboard count everyone's work items for its viewers** (`counts_everyone`). It needs a project. A viewer is still counted only what they could open in Plane, so it shows nobody a work item they could not find there. It goes off when the dashboard is set to no project, or to another by someone who is no admin; a copy starts without it. Whoever may change the dashboard may turn it off. KPI marks and goals do not follow it: they keep the rule of 0043.
- **Edit and Remove show while the widgets are being edited**, which "Edit the widgets" starts and "Done" ends.

## Consequences

- A dashboard can say what expires this month without anyone updating a status, and a list can lead with what has waited longest.
- On a dashboard that counts everyone's, a member reads the project's totals, and in a chart, a ranking or a table by assignee every colleague's bar or row, as before 0043. The admin who turns it on decides that for each dashboard.
- Whoever sees a dashboard sees what its fields say. A field not everyone in the project may read does not belong on a dashboard shared with them, and the work items show it to them in any case: Plane has no permission for one field.
- The rows of a checklist and the columns of a list are the fields' keys, as elsewhere: a copy of a dashboard counts the fields of those keys where it lands.
- A template with no label, or a label that several templates share, does not tell its work items apart.
