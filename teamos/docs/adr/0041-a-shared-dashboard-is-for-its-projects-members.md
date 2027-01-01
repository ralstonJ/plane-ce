# 0041. A shared dashboard is for its project's members

- Status: Accepted; amended by [0045](0045-a-shared-dashboard-of-no-project-is-for-everyone.md) (a shared dashboard of no project is seen by everyone in the workspace)
- Date: 2026-12-27
- Amends: [0010](0010-dashboards-read-plane-live.md) (who sees a shared dashboard)

## Context

A shared dashboard was seen by every member of the workspace. Each widget counted only what the viewer could read, so nothing leaked, but everyone had every team's dashboards in their tabs, and a dashboard about the whole company, such as the company's goals, was open to all.

## Decision

- **A shared dashboard of a project is seen by the members of that project**, guests included, and by nobody else in the workspace.
- **A shared dashboard of no project**, which counts across projects (the company's goals, say), **is seen by the instance admin only.**
- **The instance admin sees every shared dashboard.** Of a project they are not in, the project is still counted and never named ([0010](0010-dashboards-read-plane-live.md)).
- **The owner always sees their own**, private or shared, whatever its project.
- An admin of the workspace sees no more than a member does; they still change or delete the shared dashboards they see.
- Nothing is stored for this: it follows the dashboard's project and Plane's project membership as they are when the dashboard is opened.

## Consequences

- Joining a project brings its shared dashboards, and leaving it takes them away.
- A dashboard meant for everyone, such as "my own goals", can no longer be shared with the whole workspace: it is made for a project, or each person makes their own.
- A shared dashboard whose owner has left, in a project no admin of the workspace is in, is kept or deleted by the instance admin (when they are an admin of the workspace too).
- Someone refused reads why: a shared dashboard is seen by the members of its project, and one of no project by the instance admin.
