# 0030. Scored KPIs are rows of their own, scored by the line manager

- Status: Accepted
- Date: 2026-12-25
- Amends: [0011](0011-kpis-are-dashboards-of-measures.md) (a KPI that is counted stays a dashboard; a KPI that is judged gets tables and widgets of its own)
- Amended by: [0031](0031-company-goals-linked-to-work-items.md) (a goal is linked to work items and has a status); [0032](0032-goals-in-three-levels-marked-from-work-items.md) (three levels; marks of 0, 1 or 2, by hand or from work items); [0043](0043-admins-see-everyones-figures-others-their-own.md) (the line manager still reads and marks their people; only the instance admin and the workspace's admins change goals and forms, and they mark anyone)

## Context

[0011](0011-kpis-are-dashboards-of-measures.md) made a KPI a dashboard of measures counted from work items: how many were completed, how long they took. A company also sets KPIs per role that nothing counts: each has a weight, belongs to a group shared by several roles, the group serves a goal, and the person's line manager judges it every quarter. A dashboard of measures cannot hold a weight, a judgement or who gave it.

## Options

- Keep [0011](0011-kpis-are-dashboards-of-measures.md) alone, and hold the scores in a work item template. No new tables; but a weight that must total 100, "only the line manager" and a quarter are not rules a template can keep.
- Tables of our own for goals, groups, KPIs, each role's form and each person's scores, with the org chart deciding who scores whom.

## Decision

The second, in `kpis.py` and `models/kpis.py` (`teamos_kpi_*`).

- A **goal** has a name. A **group** has a name and one goal. A **KPI** belongs to one group and has a name, a description and a target in words. Any number of roles use the same KPI.
- A **role's form** is its KPIs, each with a whole weight from 1 to 100. The weights total 100, or the form is empty.
- A **score** is one person's, for one KPI and one quarter of a year: a whole percent from 0 to 150 and a note, with who gave it. 100 meets the expectation. The **mark** follows from the percent and is never typed: over 100 exceeds, 100 meets, under 100 is below.
- A person's **total** for a quarter is the sum of weight times percent over the weights of the KPIs scored so far, to one decimal, so a form half scored is not read as half failed.
- **Who.** A line manager is anyone with people under them in the org chart. A line manager or an admin of the workspace changes the library (goals, groups, KPIs). A line manager changes the form of a role under theirs, or held by someone under them, and scores the people under them; an admin does both for everyone. Nobody scores themselves by being a manager: a person is under those above them only. A person's scores are read by them, by those above them and by admins.
- **On dashboards.** Three widget kinds (`kpi_widgets.py`) show the scores for the person looking, by the same rule, and say how many people's scores were left out.

## Consequences

- A company's KPIs, weights, groups and goals are data in its workspace: the code names none.
- A counted KPI is still a dashboard ([0011](0011-kpis-are-dashboards-of-measures.md)); the two can sit on one dashboard.
- A score is a judgement, not a measurement: nothing checks it against the work items. A target is words.
- A goal, group or KPI in use is not removed: a KPI on a form or with a score, a group with KPIs and a goal with groups are refused, with the reason.
- A person who changes role keeps the scores given; their scorecard shows the form of the role they hold now.
- Changes to the library, a form and a person's scores are in the audit trail.
