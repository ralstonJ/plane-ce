/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { EIssueLayoutTypes } from "@plane/types";
import type { IIssueDisplayFilterOptions } from "@plane/types";

/**
 * The layouts of work items TeamOS offers: the table and the calendar. The list, the board and the timeline are
 * not offered: a list or board grouped by label or assignee can remove labels or assignees it has not loaded.
 */
export const TEAMOS_LAYOUTS: EIssueLayoutTypes[] = [EIssueLayoutTypes.CALENDAR, EIssueLayoutTypes.SPREADSHEET];

/** The person's display settings with a layout TeamOS offers: the table, for whoever had another one saved. */
export const withOfferedLayout = (displayFilters: IIssueDisplayFilterOptions): IIssueDisplayFilterOptions =>
  displayFilters.layout && TEAMOS_LAYOUTS.includes(displayFilters.layout)
    ? displayFilters
    : { ...displayFilters, layout: EIssueLayoutTypes.SPREADSHEET };
