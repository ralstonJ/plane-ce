# 0050. Logins are synced once a minute, and a dashboard's widgets share one request

- Status: Accepted
- Date: 2026-12-30

## Context

Every TeamOS request looked at the workspace's members (`logins.sync`) and loaded the role map before its own work. A dashboard made one request for each widget, so twelve widgets did all of that twelve times, for the same answer.

Plane adds members with `bulk_create` and `update()` on some paths, which send no signal. That is why the members were looked at on every read.

## Decision

- **A read syncs the logins at most once a minute** for each workspace. The time of the last look is in the cache.
- **A change that sends a signal is seen at once**: a membership or a person of the chart that is saved or deleted takes that mark away. So does an edit of a person in the chart.
- **Someone who has no place in the chart is always looked for**, so a person who has just joined has theirs at their first request.
- **The widgets of a dashboard that ask at the same moment share one request** (`…/dashboards/<id>/data/`). A look at another period is still a request of its own.

## Consequences

- A change by a path that sends no signal can take up to a minute to show to others in the chart. Whether someone may enter the workspace is still read on every request.
- The figures of a dashboard's widgets appear together, when the slowest is counted.
