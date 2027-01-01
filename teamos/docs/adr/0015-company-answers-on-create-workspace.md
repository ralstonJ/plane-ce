# 0015. The company's time zone, industry and working week are asked on God mode's Create workspace form

- Status: Accepted
- Date: 2026-12-15

## Context

KPIs and deadlines will be timed in the company's working days and hours. The owner wants the company's time zone, industry and working week asked when the workspace is set up for the first time: on God mode's Create workspace form, where its name is first set. Plane's workspace already has a time zone of its own (`Workspace.timezone`, on the General settings page), and Plane's create request already carries it.

## Options

- Ask on the instance admin's first sign-up form, before any workspace exists, keep the answers for the installation, and give them to each workspace when it is created.
- Ask on the Create workspace form, in the same request as Plane's fields.
- Ask afterwards, on the General settings page only.

## Decision

The Create workspace form asks them (`apps/admin/teamos/components/company-fields.tsx`), in the same request as Plane's fields. The sign-up form was tried first and dropped at the owner's word: it needed answers kept for a workspace that did not exist yet. A country, which filled in the time zone, was dropped too: a country does not always say the time zone, and the time zone is what the timing needs.

Settled without the owner:

- **The industry and working week are workspace settings** (`workspace_settings.py`), shown and changed on Plane's General settings page under Plane's workspace details, not on the Admin page.
- **The time zone is Plane's own**: the form sends Plane's `timezone` field, and Plane's serializer checks and saves it. TeamOS keeps no second time zone.
- **They are checked before the workspace is made** (`workspaces.room(request.data)`): one that does not pass refuses the request with the reason, and no workspace is left half set up.
- **All three are required**, at the owner's word: Create workspace stays off until they are filled in, the server refuses a create request that leaves out the industry or the working week, and an industry, once picked, cannot be set back to none. Only an admin of the workspace changes them afterwards, with Plane's own "Update workspace".
- **The time zone starts at the browser's own**, the instance admin's computer's, to be changed on the form. The lists are served to God mode by `GET /api/teamos/instances/company-choices/`, so the form and the server never disagree.

## Consequences

- A workspace created in God mode starts with the company's time zone, industry and working week, and one audit row says they came from the Create workspace form.
- A workspace that already exists, or one created another way, starts on the defaults (no industry), and must pick an industry before the General settings page saves.
