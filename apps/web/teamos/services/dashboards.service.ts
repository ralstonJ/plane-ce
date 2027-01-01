/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import type {
  TTeamosDashboard,
  TTeamosDashboardData,
  TTeamosDashboardDetail,
  TTeamosDashboardInput,
  TTeamosDashboards,
  TTeamosWidget,
  TTeamosWidgetData,
  TTeamosWidgetInput,
  TTeamosWidgetItems,
} from "@/teamos/types";
import { TeamosAPIService, TeamosApiError, toTeamosError } from "./api.service";

/** A widget waiting for its figures, asked for with the others of its dashboard. */
type TWaiting = { widgetId: string; resolve: (data: TTeamosWidgetData) => void; reject: (error: Error) => void };

/** Dashboards made of widgets (dashboards.py), and what each widget counts for the person looking (widgets.py). */
export class TeamosDashboardsService extends TeamosAPIService {
  /** The widgets asked for at the same moment, by the address of their dashboard's data. */
  private waiting = new Map<string, TWaiting[]>();

  private base(workspaceSlug: string) {
    return `/api/teamos/workspaces/${workspaceSlug}/dashboards/`;
  }

  async list(workspaceSlug: string): Promise<TTeamosDashboards> {
    return this.read<TTeamosDashboards>(this.base(workspaceSlug));
  }

  async add(workspaceSlug: string, input: TTeamosDashboardInput): Promise<{ dashboard: TTeamosDashboard }> {
    return this.send("post", this.base(workspaceSlug), input);
  }

  async detail(workspaceSlug: string, dashboardId: string): Promise<TTeamosDashboardDetail> {
    return this.read<TTeamosDashboardDetail>(`${this.base(workspaceSlug)}${dashboardId}/`);
  }

  async change(
    workspaceSlug: string,
    dashboardId: string,
    input: TTeamosDashboardInput
  ): Promise<{ dashboard: TTeamosDashboard }> {
    return this.send("patch", `${this.base(workspaceSlug)}${dashboardId}/`, input);
  }

  async remove(workspaceSlug: string, dashboardId: string): Promise<{ done: string }> {
    return this.send("delete", `${this.base(workspaceSlug)}${dashboardId}/`);
  }

  async addWidget(
    workspaceSlug: string,
    dashboardId: string,
    input: TTeamosWidgetInput
  ): Promise<{ widget: TTeamosWidget }> {
    return this.send("post", `${this.base(workspaceSlug)}${dashboardId}/widgets/`, input);
  }

  async changeWidget(
    workspaceSlug: string,
    dashboardId: string,
    widgetId: string,
    input: TTeamosWidgetInput
  ): Promise<{ widget: TTeamosWidget }> {
    return this.send("patch", `${this.base(workspaceSlug)}${dashboardId}/widgets/${widgetId}/`, input);
  }

  async removeWidget(workspaceSlug: string, dashboardId: string, widgetId: string): Promise<{ done: string }> {
    return this.send("delete", `${this.base(workspaceSlug)}${dashboardId}/widgets/${widgetId}/`);
  }

  /** A widget's figures; with a look (a period, two quarters), those of another stretch of time than its own,
   * for this look only. The widgets of a dashboard that ask at the same moment, as when it opens, share one
   * request: the server then reads who is asking once, not once per widget. */
  async widgetData(
    workspaceSlug: string,
    dashboardId: string,
    widgetId: string,
    look: Record<string, string> = {}
  ): Promise<TTeamosWidgetData> {
    const dashboard = `${this.base(workspaceSlug)}${dashboardId}/`;
    if (Object.keys(look).length > 0) {
      return this.read<TTeamosWidgetData>(`${dashboard}widgets/${widgetId}/data/`, look);
    }
    const url = `${dashboard}data/`;
    return new Promise((resolve, reject) => {
      const together = this.waiting.get(url);
      if (together) {
        together.push({ widgetId, resolve, reject });
        return;
      }
      this.waiting.set(url, [{ widgetId, resolve, reject }]);
      setTimeout(() => void this.readTogether(url), 0);
    });
  }

  private async readTogether(url: string): Promise<void> {
    const together = this.waiting.get(url) ?? [];
    this.waiting.delete(url);
    try {
      const widgets = [...new Set(together.map((one) => one.widgetId))].join(",");
      const { data, errors } = await this.read<TTeamosDashboardData>(url, { widgets });
      for (const { widgetId, resolve, reject } of together) {
        const refused = errors[widgetId];
        if (data[widgetId]) resolve(data[widgetId]);
        else if (refused) reject(new TeamosApiError(refused.error, refused.code, refused.status, refused));
        else reject(new TeamosApiError("The server left this widget out of its answer.", "unexpected"));
      }
    } catch (error) {
      for (const { reject } of together) reject(toTeamosError(error));
    }
  }

  /** The work items behind one figure of a widget: of a bar (`bar`), of a point of a line (`point`), or of a
   * number; with the look the page is on. */
  async widgetItems(
    workspaceSlug: string,
    dashboardId: string,
    widgetId: string,
    asked: Record<string, string> = {}
  ): Promise<TTeamosWidgetItems> {
    return this.read<TTeamosWidgetItems>(`${this.base(workspaceSlug)}${dashboardId}/widgets/${widgetId}/items/`, asked);
  }
}

export const dashboardsService = new TeamosDashboardsService();
