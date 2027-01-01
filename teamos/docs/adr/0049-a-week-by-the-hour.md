# 0049. A week of the calendar is drawn by the hour when its date has a time

- Status: Accepted
- Date: 2026-12-30
- Amends: [0048](0048-the-calendar-by-any-date.md) (a date and time keeps its time of day when its card moves, except on the hours of a week)

## Context

The calendar shows work items by any date ([0048](0048-the-calendar-by-any-date.md)), but only by its day. Whoever plans visits needs to see at what time each one is, and Plane's week is a list of cards for each day.

## Decision

- **A week is drawn by the hour when the date shown has a time**: a date and time field, or when the work items were created, updated or completed. The due date, the start date and a date field have no time, so their week stays Plane's. So do every month, and a phone. It is not a setting.
- **A date and time at 00:00 is one with no time.** Its card is in a row "All day" over the hours. That is what a work item added on a day starts with, and the field keeps no other sign of it.
- **A card dropped on the hours gets that day and time**, to the quarter of an hour; dropped on "All day" it goes to 00:00. In a month a card still keeps its time.
- **A card stands for an hour.** A date has a beginning and no end. Two cards share the width of a day; of three or more within an hour, the first is shown and the others are behind a button that counts them.
- **The page asks for the times by themselves**, with the request the table layout already has for the values of its fields. Plane's list of work items, its groups and its paging are as they were.

## Consequences

- Something planned for exactly midnight reads as having no time.
- How long a visit takes is not shown. A second field for its end would be needed, chosen beside the first.
- Marked lines in Plane's `calendar.tsx` can conflict when a Plane release is merged. The hours themselves are in our folder.
