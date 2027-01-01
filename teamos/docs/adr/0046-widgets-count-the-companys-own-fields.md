# 0046. A dashboard's widgets count the company's own fields

- Status: Accepted
- Date: 2026-12-29
- Amended by: [0047](0047-dashboards-for-a-role.md) (conditions on dates, ten of them, all or one)

## Context

A widget counted work items by what Plane keeps of them: state, priority, assignee, project. What a company records in its own fields, such as the outcome of a visit or its location, could not be charted or filtered on, so a project whose meaning is in its fields had no useful dashboard. A dashboard already reads two date and time fields for its times ([0038](0038-a-dashboard-times-between-two-fields.md)).

## Decision

- **A bar chart, the horizontal bars and a table count by a field.** Where they ask what to count by, a field of the workspace is a choice (`field:<key>`): a bar or a row for each value the field has on the work items counted, the most work items first, then one for those with no value. The fields offered are of type choice, text, person and checkbox. A number, a date and a date and time have too many values to be bars.
- **A text is one value whatever its case, its spacing and a full stop at its end**, and its bar is named as most of its work items spell it. Fields filled by an import or by hand are rarely spelt one way.
- **Every widget that counts work items takes up to five conditions on fields** ("Only where"), with its other filters: a field is, is not or contains a value, or has one at all. All of them must be met. A person, a number and a date are asked only whether they have a value.
- **A condition also asks of a work item's state and its labels, by name.** The filters know a state by its group, so a widget could not tell "For approval" from "On hold", which are both started. A label is what a work item template puts on each kind of record in one project, so it tells the kinds apart. They are named `plane:state` and `plane:label`, which no field's key can be.
- **A field is named by its key**, as a dashboard's two time fields are. A dashboard copied or started from a template counts the field of that key where it lands.
- **The editor offers the fields of the dashboard's project**: those its templates ask for and its work items carry. A dashboard of no project is offered the workspace's fields in use. A save accepts any field of the workspace in use.
- **The values are read where they are**, from `teamos_field_value`, for the work items the widget already counts for whoever is looking ([0043](0043-admins-see-everyones-figures-others-their-own.md)). Nothing is copied ([0010](0010-dashboards-read-plane-live.md)).

## Consequences

- A project such as a visit log gets a chart of its outcomes and a number for the visits still without one, with no code for that project.
- A text field with a different value on every work item makes a bar a work item. "Bars at most" keeps the chart readable and says how many values are not shown; a choice field is the better type for such a list.
- A widget counts a field retired since, whose values stay readable. One whose field is no longer in the workspace has no bars and says so; a condition on such a field matches nothing.
- A state or a label is matched by its name. Renamed in its project, it leaves the widgets that ask for the old name empty until they are changed.
- A condition on who a person field names, or on the size of a number or a date, is not offered yet. Sums and averages of a number field are not a measure yet either.
- Someone who is not in a dashboard's project is offered none of its fields, as they are not told which project it is.
