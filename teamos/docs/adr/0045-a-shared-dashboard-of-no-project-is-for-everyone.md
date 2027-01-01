# 0045. A shared dashboard of no project is for everyone in the workspace

- Status: Accepted
- Date: 2026-12-29
- Amends: [0041](0041-a-shared-dashboard-is-for-its-projects-members.md) (who sees a shared dashboard of no project)

## Context

A shared dashboard of no project, such as the company's goals, was seen by the instance admin only ([0041](0041-a-shared-dashboard-is-for-its-projects-members.md)), because every viewer got the whole company's figures on it. Since [0043](0043-admins-see-everyones-figures-others-their-own.md) a viewer who is no admin gets their own figures. The company wants everyone to open the company goals dashboard and find their own goals there.

## Decision

- **A shared dashboard of no project is seen by everyone in the workspace**, guests included. One of a project stays with the members of that project, and the instance admin still sees every shared dashboard.
- **The Company goals progress widget lists a viewer who is no admin their own company goals**: those that they hold a goal under in the quarter, with their own marks. A line manager also gets those of the people under them, whose marks they read in KPIs ([0043](0043-admins-see-everyones-figures-others-their-own.md)). The instance admin and the workspace's admins get every company goal and everyone's marks.
- Someone with no goal under a company goal reads that, in place of an empty list.

## Consequences

- Any member can share a dashboard of no project, and it then shows in everyone's tabs; before [0041](0041-a-shared-dashboard-is-for-its-projects-members.md) every shared dashboard did.
- A shared dashboard of no project that was made for the instance admin alone is now open to the workspace: each viewer still gets only the figures they may read.
- A company goal nobody under a viewer works towards is not on their dashboard. They still read every company goal on the KPIs page.
