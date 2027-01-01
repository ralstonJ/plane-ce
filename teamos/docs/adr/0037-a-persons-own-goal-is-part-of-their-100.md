# 0037. A person's own goal is part of their 100%

- Status: Accepted
- Date: 2026-12-26
- Amends: [0035](0035-a-goal-of-one-person-alone.md) (what the weight of a person's own goal means)

## Context

[0035](0035-a-goal-of-one-person-alone.md) gave a person goals of their own, each with a weight "beside" the role's weights. The role's form totals 100%, so a person with an own goal of 25% saw weights that totalled 125%. The total was still right, since it is weighted over all the goals, but the percentages on screen did not add up and a weight did not mean what it said.

## Decision

- **A person's weights total 100%.** A goal of their own counts for the weight it was given. The role's goals share what is left, in the proportions of the role's form, in whole percents: with an own goal of 25%, a role's 50, 30 and 20 count for 38, 22 and 15.
- **The role's form is not changed.** It still totals 100% and is the same for every holder; only the person with goals of their own sees the smaller figures, and each row keeps the weight it has on the form (`form_weight`) beside the weight it counts for (`weight`).
- **A person's own goals take at most 100% together.** One that would take more is refused, with how much is left.
- With no goal of the role's, or own goals that take all 100%, every goal keeps its proportion of 100.

## Consequences

- The Weight column on a person's results always adds up to 100%, and the total is weighted by what is shown.
- Two holders of one role may show different weights for the same goal, when one of them has goals of their own.
- Rounding to whole percents moves a total by at most a hundredth or two.
