# 0040. Every quarter has its own goals

- Status: Accepted
- Date: 2026-12-27
- Amends: [0032](0032-goals-in-three-levels-marked-from-work-items.md) (a goal for a role stood for every quarter; only its marks were of a quarter)

## Context

A goal for a role, or for one person, had no quarter: it stood until it was changed or archived, and each quarter only added marks to it. So next quarter's goals could not be set before it began without changing this quarter's, and a goal reworded in April changed what January's marks appeared to be about. Companies set goals a quarter at a time and want last quarter's kept as they were.

## Decision

- **A goal for a role, and a person's own goal, is a goal of one quarter** (`year` and `quarter` on `teamos_kpi`). A role's form, its weights that total 100% and a person's own goals are therefore of a quarter too. Company goals and department goals are not: they stand across quarters, and a quarter's goals are under them.
- **A goal that goes on into the next quarter is copied there.** The copy is a row of its own, so changing it never changes the quarter before. "Copy the goals of …" brings each role's form and each person's own goals, with their weights, into a quarter from the latest earlier quarter that has goals, only where the quarter has none for that role or person yet. Nothing is copied by itself when a quarter begins.
- **The next quarter's goals are set before it begins**, and any later quarter's. They are marked once it has begun.
- **A quarter that has ended is read, not changed**: its goals are not added, changed, archived, restored or moved on a form. Its marks may still be given, and a goal may still be deleted for good with its marks.
- **A name is unique within a quarter**: a role, or a person, has one goal of a name in a quarter.
- **The goals that existed before this** became goals of the quarter the upgrade ran in. A goal that had marks in another quarter got a copy in that quarter, on its role's form with the same weight, and those marks moved to the copy.
- **A dashboard widget set on one goal follows it by name** into the other quarters it shows, since each quarter's goal is another row.

## Consequences

- A quarter with no goals shows no goals and no totals until its goals are set or copied: someone has to do it each quarter.
- A past quarter always shows the goals, targets and weights it was marked on.
- The same goal over four quarters is four rows; a report over time matches them by name, so renaming a goal in one quarter breaks that line.
- A measured goal copied forward counts the new quarter's work items with the same measure.
