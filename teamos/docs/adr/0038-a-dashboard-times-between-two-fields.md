# 0038. A dashboard may time its work items between two fields

- Status: Accepted
- Date: 2026-12-26

## Context

A dashboard's times (average and total time, the rankings, each person against the team) were the time a work item spent in progress, read from Plane's record of its state changes. Work items that another system sends in already finished, such as a shift with its clock-in and clock-out, never spend time in progress: their time is in two date and time fields. Their dashboards showed no time at all, while a goal measured on the same fields did.

## Decision

A dashboard has an optional pair of date and time fields of its project, a start and an end (`teamos_dashboard.time_start`, `time_end`, the fields' keys). When set, every time on that dashboard is the time from the one to the other; when not, it is the time in progress, as before. The choice is the dashboard's, not each widget's, so all its widgets time the same way. It is made in Edit the dashboard, needs the dashboard to count one project, and is cleared when the project changes.

A work item with a start and no end runs up to now while it is open; one without a start has no time.

## Consequences

- A project fed by a hook gets working time widgets with no code for that project: the fields are data.
- The widgets' own words still say "time in progress"; a dashboard that times by fields names what it shows in its widgets' titles and labels.
- Two ways to time exist, so a figure is only comparable between dashboards that time the same way.
