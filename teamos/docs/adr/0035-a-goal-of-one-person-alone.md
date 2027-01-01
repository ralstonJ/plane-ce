# 0035. A person may have goals of their own, beside the goals of their role

- Status: Accepted
- Date: 2026-12-26
- Amends: [0033](0033-an-individual-goal-belongs-to-one-role.md) (a goal belonged to a role, never to a person)

## Context

Since [0033](0033-an-individual-goal-belongs-to-one-role.md) every goal is a role's, so everyone who holds a role has the same goals. A line manager also agrees things with one person: a certification, a project only they lead, something to put right. Putting that on the role's form gives it to everyone else in the role, and a role made for one person bends the org chart to fit a goal.

## Options

- **A role of one**: no new code, and a false org chart.
- **A goal of one person**, added from that person's results. What is left is its weight, since a role's weights total 100:
  - make room in the role's 100 for that person only: every personal goal then needs the role's weights reworked for one person;
  - give it a weight of its own and weigh the total over everything the person has. The total is already a weighted mean over the goals that have a mark, so nothing else changes.

## Decision

- **A goal may be one person's alone** (`teamos_kpi.person`, with `weight`). It has no role. It is added from the person's results, under a company goal, by whoever marks that person: those above them in the org chart and admins.
- **Its weight is its own**, from 1 to 100, beside the weights of the role's goals. The person's total is the marks weighted over all their goals, the role's and their own, divided by the weights of those that are marked: a personal goal of 25 beside a form of 100 counts for a fifth.
- **It is marked like any other goal**: by hand by the line manager, or from work items.
- **It follows the person.** When their role changes it stays theirs; on the Goals tab it is listed with the role they hold today, tagged "Only <name>". It is archived, restored and deleted as a role's goal is. A name is taken once among a person's own goals.
- **Everywhere a person's goals are read, theirs are included**: their results, the roll-up on the Goals tab, and the dashboard widgets about a person or about people. A widget about a role as a whole shows the role's form.

## Consequences

- A person's weights no longer total 100 when they have a goal of their own; the page says the total is weighted over all their goals.
- Two people in one role can have different totals for the same marks on the role's goals. That is the point, and it is visible: each personal goal says whose it is.
- The goal of a person who has left the org chart is changed by an admin only.
