/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

/**
 * The date that places a work item on Plane's calendar, by its name: target_date (the due date, as in Plane) or
 * start_date, which Plane groups by itself, or teamos_day_<date>, whose day the server gives each work item under
 * that name (apps/api/plane/teamos/calendar_days.py). Plane's stores call these from marked lines, so nothing here
 * imports a store; the calendar itself is calendar-dates.tsx.
 */

import type { IIssueDisplayFilterOptions, TIssue, TIssueGroupByOptions } from "@plane/types";
import type { TTeamosWorkItemField } from "@/teamos/types";

export const DUE_DATE = "target_date";
export const START_DATE = "start_date";
export const DAY = "teamos_day_";

/** The name of the date the calendar shows the work items by: the group its store and its requests use. */
export const teamosCalendarDay = (displayFilters: IIssueDisplayFilterOptions | undefined): TIssueGroupByOptions =>
  (displayFilters?.calendar?.teamos_date ?? DUE_DATE) as TIssueGroupByOptions;

/** The work item's day (YYYY-MM-DD) on a calendar by that date. */
export const teamosDayOf = (issue: Partial<TIssue> | undefined, name: string): string | null | undefined =>
  (issue as Record<string, string | null | undefined> | undefined)?.[name];

/** "Load more" asks for one day without the group, so its work items come without their day: it is that day. */
export function teamosKeepDay(issues: TIssue[], name: string | null | undefined, day: string | undefined) {
  if (!day || !name?.startsWith(DAY)) return;
  issues.forEach((issue) => Object.assign(issue, { [name]: day }));
}

// ---- a field changed beside the calendar (in a work item's peek), which moves its card ----------------------------
type TListener = (issueId: string, fields: TTeamosWorkItemField[]) => void;
const listeners = new Set<TListener>();

export const tellCalendar: TListener = (issueId, fields) => listeners.forEach((listener) => listener(issueId, fields));

export function onFieldsChanged(listener: TListener) {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}
