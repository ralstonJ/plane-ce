/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import type {
  TTeamosGoalDetail,
  TTeamosGoalStatus,
  TTeamosGoals,
  TTeamosKpiLibrary,
  TTeamosKpiMark,
  TTeamosKpiMeasureFields,
  TTeamosKpiMeasurePreview,
  TTeamosKpiScorecard,
  TTeamosKpiWorkItems,
  TTeamosWorkItemGoal,
} from "@/teamos/types";
import { TeamosAPIService } from "./api.service";

/** Goals in three levels (kpis.py): company goals, department goals, individual goals, each role's form and
 * each person's marks. */
export class TeamosKpisService extends TeamosAPIService {
  /** The quarter the KPIs page shows; null: the one today is in. */
  private period: { year: number; quarter: number } | null = null;

  private base(workspaceSlug: string) {
    return `/api/teamos/workspaces/${workspaceSlug}/kpis/`;
  }

  /** Every quarter has its own goals: from here on the goals are read, added and changed for this quarter
   * (null: the one today is in). The KPIs page calls it when its quarter is chosen, and with null as it closes. */
  show(period: { year: number; quarter: number } | null) {
    this.period = period;
  }

  private when() {
    return this.period ? `?year=${this.period.year}&quarter=${this.period.quarter}` : "";
  }

  async library(workspaceSlug: string): Promise<TTeamosKpiLibrary> {
    return this.read<TTeamosKpiLibrary>(this.base(workspaceSlug), this.period ?? {});
  }

  /** Start the quarter shown from the goals of the latest earlier quarter that has any. */
  async copy(workspaceSlug: string): Promise<TTeamosKpiLibrary> {
    return this.send("post", `${this.base(workspaceSlug)}copy/${this.when()}`);
  }

  /** A change to a company goal ("goals/"), a department goal ("groups/") or an individual goal ("items/<id>/");
   * the answer is the library after it. */
  async change(
    workspaceSlug: string,
    method: "post" | "patch" | "delete",
    path: string,
    data: object = {}
  ): Promise<TTeamosKpiLibrary> {
    return this.send(method, `${this.base(workspaceSlug)}${path}${this.when()}`, data);
  }

  /** A role's form: its KPIs in order, whose weights total 100 (none clears it). */
  async setForm(
    workspaceSlug: string,
    roleId: string,
    kpis: { kpi_id: string; weight: number }[]
  ): Promise<TTeamosKpiLibrary> {
    return this.send("put", `${this.base(workspaceSlug)}roles/${roleId}/${this.when()}`, { kpis });
  }

  /** The company's goals, each with its progress and the roles involved, for the person looking. */
  async goals(workspaceSlug: string): Promise<TTeamosGoals> {
    return this.read<TTeamosGoals>(`/api/teamos/workspaces/${workspaceSlug}/goals/`, this.period ?? {});
  }

  async goal(workspaceSlug: string, goalId: string): Promise<TTeamosGoalDetail> {
    return this.read<TTeamosGoalDetail>(`/api/teamos/workspaces/${workspaceSlug}/goals/${goalId}/`);
  }

  /** Say whether a goal was achieved, with a note. */
  async setGoalStatus(
    workspaceSlug: string,
    goalId: string,
    status: TTeamosGoalStatus,
    note: string
  ): Promise<TTeamosGoalDetail> {
    return this.send("put", `/api/teamos/workspaces/${workspaceSlug}/goals/${goalId}/status/`, { status, note });
  }

  private workItemGoalUrl(workspaceSlug: string, projectId: string, issueId: string) {
    return `/api/teamos/workspaces/${workspaceSlug}/projects/${projectId}/work-items/${issueId}/goal/`;
  }

  async workItemGoal(workspaceSlug: string, projectId: string, issueId: string): Promise<TTeamosWorkItemGoal> {
    return this.read<TTeamosWorkItemGoal>(this.workItemGoalUrl(workspaceSlug, projectId, issueId));
  }

  /** Link a work item to a goal, or with null take it off its goal. */
  async setWorkItemGoal(
    workspaceSlug: string,
    projectId: string,
    issueId: string,
    goalId: string | null
  ): Promise<TTeamosWorkItemGoal> {
    return this.send("put", this.workItemGoalUrl(workspaceSlug, projectId, issueId), { goal_id: goalId });
  }

  async scores(workspaceSlug: string, personId: string, year: number, quarter: number): Promise<TTeamosKpiScorecard> {
    return this.read<TTeamosKpiScorecard>(`${this.base(workspaceSlug)}people/${personId}/scores/`, { year, quarter });
  }

  /** A line manager's marks of one quarter, for the goals marked by hand; a null mark takes that mark away. */
  async setScores(
    workspaceSlug: string,
    personId: string,
    year: number,
    quarter: number,
    scores: { kpi_id: string; mark: TTeamosKpiMark | null; note: string }[]
  ): Promise<TTeamosKpiScorecard> {
    return this.send("put", `${this.base(workspaceSlug)}people/${personId}/scores/`, { year, quarter, scores });
  }

  /** The projects a goal can be marked from; with a project, its fields, labels and the words of each choice. */
  async measureFields(workspaceSlug: string, projectId = ""): Promise<TTeamosKpiMeasureFields> {
    return this.read<TTeamosKpiMeasureFields>(
      `${this.base(workspaceSlug)}measure-fields/`,
      projectId ? { project: projectId } : {}
    );
  }

  /** What a measure counts this quarter, person by person, before it is saved. */
  async measurePreview(workspaceSlug: string, projectId: string, measure: object): Promise<TTeamosKpiMeasurePreview> {
    return this.send("post", `${this.base(workspaceSlug)}measure-preview/`, { project_id: projectId, measure });
  }

  /** The work items behind a person's mark of a measured goal. */
  async workItems(
    workspaceSlug: string,
    personId: string,
    kpiId: string,
    year: number,
    quarter: number
  ): Promise<TTeamosKpiWorkItems> {
    return this.read<TTeamosKpiWorkItems>(`${this.base(workspaceSlug)}people/${personId}/work-items/`, {
      kpi: kpiId,
      year,
      quarter,
    });
  }
}

export const kpisService = new TeamosKpisService();
export const goalsKey = (workspaceSlug: string) => `TEAMOS_GOALS_${workspaceSlug}`;
export const kpisKey = (workspaceSlug: string) => `TEAMOS_KPIS_${workspaceSlug}`;
