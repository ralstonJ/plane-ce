# Decision records

Each file here records one decision about TeamOS: what we knew, what we chose, and what follows from it. Read them to learn why the repository is the way it is, before changing something that looks odd.

| No.                                                              | Decision                                                                                                                      | Status                                                      |
| ---------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------- |
| [0001](0001-build-inside-our-own-copy-of-plane.md)               | Build TeamOS inside our own copy of Plane                                                                                     | Accepted                                                    |
| [0002](0002-one-private-repository.md)                           | Keep our copy of Plane in one private repository                                                                              | Accepted                                                    |
| [0003](0003-backend-inside-plane.md)                             | Build the backend as a Django app inside Plane's                                                                              | Accepted                                                    |
| [0004](0004-own-tables-in-plane-database.md)                     | Keep the company data in tables of our own in Plane's database                                                                | Accepted                                                    |
| [0005](0005-merge-plane-releases-before-go-live.md)              | Merge Plane's releases after the last phase, before go-live                                                                   | Accepted                                                    |
| [0006](0006-shared-with-other-companies.md)                      | Share TeamOS with other companies, each on its own installation                                                               | Accepted                                                    |
| [0007](0007-workspaces-in-god-mode-only.md)                      | Create workspaces in God mode only, so many per installation                                                                  | Accepted                                                    |
| [0008](0008-sign-up-by-invitation-sign-in-by-code.md)            | Sign up by invitation only, sign in by a unique code                                                                          | Partly superseded by 0019                                   |
| [0009](0009-only-the-instance-admin-edits-the-org-chart.md)      | Only the instance admin edits the org chart                                                                                   | Accepted                                                    |
| [0010](0010-dashboards-read-plane-live.md)                       | Dashboards are data, and their widgets read Plane's tables live                                                               | Accepted                                                    |
| [0011](0011-kpis-are-dashboards-of-measures.md)                  | A KPI is a dashboard of general measures, not widgets of its own                                                              | Accepted                                                    |
| [0012](0012-inbound-webhooks.md)                                 | Inbound webhooks take the sender's own JSON, with a secret per hook                                                           | Accepted                                                    |
| [0013](0013-one-way-in-for-outside-sources.md)                   | Inbound webhooks are the one way in for outside sources, pushed or pulled                                                     | Accepted                                                    |
| [0014](0014-retention.md)                                        | Retention: a setting per kind of row, removed by a daily cut, the audit trail kept unless an admin says                       | Accepted                                                    |
| [0015](0015-company-answers-on-create-workspace.md)              | The company's time zone, industry and working week are asked on God mode's Create workspace form                              | Accepted                                                    |
| [0016](0016-workspace-settings-are-the-super-users.md)           | Workspace settings, but Members, are the super user's; invitations are the admins'                                            | Partly superseded by 0051                                   |
| [0017](0017-a-manager-chosen-by-hand.md)                         | A manager can be chosen by hand, anyone on a higher level                                                                     | Accepted                                                    |
| [0018](0018-god-mode-setup-checks-the-address-first.md)          | God mode's setup checks the address first, with an emailed code                                                               | Code replaced by [0023](0023-super-admin-from-plane-env.md) |
| [0019](0019-passwords-in-the-web-app-too.md)                     | Passwords in the web app too, beside the emailed code                                                                         | Accepted                                                    |
| [0020](0020-workspace-admins-place-people.md)                    | Workspace admins place people: role, reporting role and manager                                                               | Accepted                                                    |
| [0021](0021-members-read-and-change-a-status.md)                 | Members read projects, cycles and work items, and change a work item's status                                                 | Superseded by 0026                                          |
| [0022](0022-invitation-link-is-a-token.md)                       | The invitation link is a token, and sets up the account without a code or name                                                | Accepted                                                    |
| [0024](0024-names-come-from-the-org-chart.md)                    | A person's name comes from the org chart                                                                                      | Accepted                                                    |
| [0023](0023-super-admin-from-plane-env.md)                       | The super admin is made from plane.env, and only they invite another instance admin                                           | Accepted                                                    |
| [0025](0025-email-through-microsoft-graph.md)                    | Email can go through Microsoft 365 with Microsoft Graph, beside SMTP                                                          | Accepted                                                    |
| [0026](0026-members-follow-the-org-chart.md)                     | Members create and change work as the org chart allows, in every workspace                                                    | Accepted                                                    |
| [0028](0028-two-factor-sign-in.md)                               | Two-factor sign-in with an authenticator app, held in the one function that makes sessions                                    | Accepted                                                    |
| [0029](0029-linear-import.md)                                    | A Linear team is imported as one project, from the project's settings or by a command, and can be imported again              | Accepted                                                    |
| [0030](0030-kpis-scored-by-the-line-manager.md)                  | Scored KPIs are rows of their own: a role's weighted form, scored each quarter by the line manager                            | Accepted                                                    |
| [0031](0031-company-goals-linked-to-work-items.md)               | A company goal is linked to work items; a person says whether it was achieved, and the roles involved follow from the work    | Accepted                                                    |
| [0032](0032-goals-in-three-levels-marked-from-work-items.md)     | A goal has three levels (company, department, individual); an individual goal is marked 0, 1 or 2, by hand or from work items | Accepted                                                    |
| [0034](0034-goals-tab-by-department-and-role.md)                 | The Goals tab reads company goal, department, role, individual goal; a department goal is kept but no longer named or shown   | Accepted                                                    |
| [0035](0035-a-goal-of-one-person-alone.md)                       | A person may have goals of their own beside their role's, each with its own weight, added from their results                  | Accepted                                                    |
| [0036](0036-company-goal-on-every-work-item.md)                  | Company goal is a field of every work item and a column of every project's table, chosen from the company's open goals        | Accepted                                                    |
| [0037](0037-a-persons-own-goal-is-part-of-their-100.md)          | A person's own goal counts for its weight inside their 100%, and the role's goals share what is left                          | Accepted                                                    |
| [0038](0038-a-dashboard-times-between-two-fields.md)             | A dashboard may time its work items between two fields                                                                        | Accepted                                                    |
| [0039](0039-sprints-are-planes-cycles.md)                        | Sprints are Plane's cycles, compared by the stretch they end in                                                               | Accepted                                                    |
| [0040](0040-every-quarter-has-its-own-goals.md)                  | Every quarter has its own goals for roles and people                                                                          | Accepted                                                    |
| [0041](0041-a-shared-dashboard-is-for-its-projects-members.md)   | A shared dashboard is seen by its project's members; one of no project by the instance admin                                  | Accepted                                                    |
| [0042](0042-a-workspaces-setup-is-a-file.md)                     | A workspace's setup (fields, templates, dashboards, hooks) can be exported to a file and imported                             | Accepted                                                    |
| [0043](0043-admins-see-everyones-figures-others-their-own.md)    | Admins see everyone's figures and goals; anyone else their own, a line manager their people's marks too                       | Accepted                                                    |
| [0044](0044-company-pages-in-a-menu-on-the-top-bar.md)           | KPIs, People and Org structure are in a nine-dot menu on Plane's top bar, not in the sidebar                                  | Accepted                                                    |
| [0045](0045-a-shared-dashboard-of-no-project-is-for-everyone.md) | A shared dashboard of no project is seen by everyone in the workspace; the company goals widget lists a non-admin their own   | Accepted                                                    |
| [0046](0046-widgets-count-the-companys-own-fields.md)            | A dashboard's widgets count the company's own fields: bars and rows by a field's values, conditions on fields                 | Accepted                                                    |
| [0047](0047-dashboards-for-a-role.md)                            | What a dashboard for a role needs: dates, the Checklist, list columns, and an admin may let one count everyone's work items   | Accepted                                                    |
| [0048](0048-the-calendar-by-any-date.md)                         | The calendar shows work items by any of their dates                                                                           | Accepted                                                    |
| [0049](0049-a-week-by-the-hour.md)                               | A week of the calendar is drawn by the hour when the date it shows has a time                                                 | Accepted                                                    |
| [0050](0050-logins-are-synced-once-a-minute.md)                  | Logins are synced once a minute, and a dashboard's widgets share one request                                                  | Accepted                                                    |
| [0051](0051-members-may-see-each-others-emails.md)               | Members may see each other's email addresses                                                                                  | Accepted                                                    |
| [0033](0033-an-individual-goal-belongs-to-one-role.md)           | An individual goal belongs to one role and is never shared; one that is not wanted is archived and can be restored            | Accepted                                                    |

## Adding one

1. Copy the template below into a new file with the next number and a few words of the title: `0007-short-title.md`.
2. Write it in plain words, and keep it short: a page at most.
3. Add it to the table above, and open a pull request.

A record is never rewritten once it is accepted. When a decision changes, write a new record, and set the old one's status to "Superseded by 00NN".

Status is one of: **Proposed** (written, not yet agreed), **Accepted**, **Superseded by 00NN**.

## Template

```markdown
# 00NN. Title: the decision, in a few words

- Status: Proposed
- Date: YYYY-MM-DD

## Context

What we knew when we decided, and what forced a choice.

## Options

- Option one
- Option two

## Decision

What we chose, stated as a rule someone can follow.

## Consequences

What gets easier, what gets harder, and what we now have to do.
```
