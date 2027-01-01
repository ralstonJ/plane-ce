# 0039. Sprints are Plane's cycles, compared by the stretch they end in

- Status: Accepted
- Date: 2026-12-26

## Context

Teams that work in sprints wanted to compare them: how much each sprint closed and left open, over recent weeks and quarter against quarter. Plane already has cycles, with a start, an end and their work items.

## Decision

A sprint is a Plane cycle with a start and an end date, not archived. Nothing is copied: two widget kinds (`sprint_widgets.py`) read the cycles and their work items when shown. A sprint's work items are those in the cycle now, cancelled ones left out; closed are the completed ones, open the rest. A sprint counts in the stretch of time it ends in; a stretch of days up to now also has the running sprint.

Both kinds count the last 7, 30 or 90 days, or two quarters side by side. The page may look at another stretch than the saved one without saving it (`GET …/data/?period=…&quarter_a=…&quarter_b=…`), which also serves the period switch of the Line chart and the Leaderboard.

## Consequences

- A project that does not use cycles shows no sprints; nothing has to be set up for one that does.
- The figures are of the cycle as it is now: a work item moved to the next cycle counts there, not in the one it left. What a sprint held when it started is not kept, so "planned against done" is not shown.
- Comparing two quarters draws the first, second, … sprint of each against each other.

## Added, not open, on the line chart (27 December 2026)

The line chart drew closed and open. Open said little: it is what is left in a sprint today, not what the sprint took on. The chart now draws closed against added: every work item put in the sprint at any time, those moved out again too. It reads the work item's activity (the lines Plane writes for a cycle, and the Linear import writes for a cycle run in Linear, [ADR 0029](0029-linear-import.md)), beside the work items in the sprint now, so a sprint with no activity yet still counts what it holds. Sprints compared keeps its open column.

## Carried over (27 December 2026)

A third kind draws a bar a sprint: the work items moved from it to a later sprint, read from the same activity lines. It is split by assignee or not. The assignees are the ones a work item has today: Plane's activity says who was assigned when, but reading it for every work item of every sprint costs more than the answer is worth, and the person who holds the work now is the one to ask. A work item taken out of a sprint and put in none is not carried over.
