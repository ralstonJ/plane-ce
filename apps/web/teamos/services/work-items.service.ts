/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import type { TTeamosColumnValues, TTeamosFieldColumn, TTeamosWorkItemField } from "@/teamos/types";
import { TeamosAPIService } from "./api.service";

/** A date field Plane's calendar can show the work items by (apps/api/plane/teamos/calendar_days.py). */
export type TTeamosCalendarDate = {
  name: string; // teamos_day_<field id>: the calendar's group
  label: string;
  key: string;
  type: "date" | "datetime";
  template_id: string | null; // the template a work item added on the calendar is made from
};

/** A work item's template fields (apps/api/plane/teamos/work_items.py). */
export class TeamosWorkItemsService extends TeamosAPIService {
  private url(workspaceSlug: string, projectId: string, issueId: string) {
    return `/api/teamos/workspaces/${workspaceSlug}/projects/${projectId}/work-items/${issueId}/fields/`;
  }

  async fields(workspaceSlug: string, projectId: string, issueId: string): Promise<TTeamosWorkItemField[]> {
    const answer = await this.read<{ fields: TTeamosWorkItemField[] }>(this.url(workspaceSlug, projectId, issueId));
    return answer.fields;
  }

  async change(
    workspaceSlug: string,
    projectId: string,
    issueId: string,
    values: Record<string, string | boolean | null>
  ): Promise<TTeamosWorkItemField[]> {
    const answer = await this.send<{ fields: TTeamosWorkItemField[] }>(
      "patch",
      this.url(workspaceSlug, projectId, issueId),
      { values }
    );
    return answer.fields;
  }

  // The template fields as columns of the table (apps/api/plane/teamos/table_columns.py).
  private columnsUrl(workspaceSlug: string, projectId: string) {
    return `/api/teamos/workspaces/${workspaceSlug}/projects/${projectId}/table-columns/`;
  }

  async columns(workspaceSlug: string, projectId: string): Promise<TTeamosFieldColumn[]> {
    const answer = await this.read<{ fields: TTeamosFieldColumn[] }>(this.columnsUrl(workspaceSlug, projectId));
    return answer.fields;
  }

  async showColumns(workspaceSlug: string, projectId: string, shown: string[]): Promise<TTeamosFieldColumn[]> {
    const answer = await this.send<{ fields: TTeamosFieldColumn[] }>("put", this.columnsUrl(workspaceSlug, projectId), {
      shown,
    });
    return answer.fields;
  }

  /** {work item id: {field id: text}}, for at most 100 work items. */
  async columnValues(workspaceSlug: string, projectId: string, issueIds: string[]): Promise<TTeamosColumnValues> {
    return this.read<TTeamosColumnValues>(`${this.columnsUrl(workspaceSlug, projectId)}values/`, {
      work_items: issueIds.join(","),
    });
  }

  // The dates of the project's calendar, and a work item moved to another day (apps/api/plane/teamos/calendar_days.py).
  private calendarUrl(workspaceSlug: string, projectId: string) {
    return `/api/teamos/workspaces/${workspaceSlug}/projects/${projectId}/calendar-dates/`;
  }

  async calendarDates(workspaceSlug: string, projectId: string): Promise<TTeamosCalendarDate[]> {
    const answer = await this.read<{ dates: TTeamosCalendarDate[] }>(this.calendarUrl(workspaceSlug, projectId));
    return answer.dates;
  }

  async moveOnCalendar(
    workspaceSlug: string,
    projectId: string,
    to: { date: string; work_item: string; day: string; time?: string }
  ): Promise<{ day: string }> {
    return this.send<{ day: string }>("post", this.calendarUrl(workspaceSlug, projectId), to);
  }
}
