# 0048. The calendar shows work items by any of their dates

- Status: Accepted
- Date: 2026-12-30

## Context

Plane's calendar puts a work item on its due date and nothing else. What a company plans by is often a field of its own, such as the day of a visit or the expiry of a licence, and its work items may have no due date at all, so their calendar was empty.

## Decision

- **Each person chooses the date**, in the calendar's header: the due date (the default, as in Plane), the start date, any date or date-and-time field of the project, or when the work items were created, updated or completed.
- **The choice is part of the calendar's own options**, beside Month or Week, in Plane's user properties (`calendar.teamos_date`, in a JSON column Plane keeps as sent). It needs no table and no migration, and a saved view keeps its own.
- **The server groups by the date**, through Plane's own request for the calendar, so paging, filters, counts and who sees what stay Plane's. The group is named by the field's id, not its label or key, so a renamed field keeps its calendars.
- **Moving a card changes the date shown**, never another. A date and time keeps its time of day, because the calendar shows only days. Plane's record of when something happened is shown and not changed.
- **A work item added on a day is made from the template that asks for the field**, with that template's rules.

## Consequences

- A visit log has a calendar of its visits, and a register one of its expiries, with no code for either.
- A work item without the date is not on the calendar. "Add existing work item" on a day finds those that have the field and no value.
- The calendar goes by one date at a time: two dates of one work item, such as its start and end, are not drawn as a span.
- Marked lines in Plane's calendar, its work item store and four files of its API can conflict when a Plane release is merged. The behaviour itself is in our folders. When Plane fixes its cycle list, our line there goes.
- A date retired from the workspace leaves the choice, and a calendar that went by it returns to the due date.
