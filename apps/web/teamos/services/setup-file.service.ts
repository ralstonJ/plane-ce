/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import type { TTeamosSetupFile, TTeamosSetupResult } from "@/teamos/types";
import { TeamosAPIService } from "./api.service";

/** The parts of a setup file a project's own pages export and import. */
type TProjectPart = "states" | "templates" | "hooks";

/** A page's Export and Import (apps/api/plane/teamos/setup_file.py): what the page shows as a JSON file, and
 * such a file added back. */
export class TeamosSetupFileService extends TeamosAPIService {
  private base(workspaceSlug: string) {
    return `/api/teamos/workspaces/${workspaceSlug}/`;
  }

  /** A project's states ("states"), or its templates ("templates") or hooks ("hooks") with the fields and templates
   * they need. */
  async ofProject(workspaceSlug: string, projectId: string, part: TProjectPart): Promise<TTeamosSetupFile> {
    return this.read<TTeamosSetupFile>(`${this.base(workspaceSlug)}projects/${projectId}/${part}/file/`);
  }

  /** The file's states, templates or hooks, added to this project. */
  async intoProject(
    workspaceSlug: string,
    projectId: string,
    part: TProjectPart,
    file: TTeamosSetupFile
  ): Promise<TTeamosSetupResult> {
    return this.send<TTeamosSetupResult>(
      "post",
      `${this.base(workspaceSlug)}projects/${projectId}/${part}/file/`,
      file
    );
  }

  /** The org structure ("structure": departments, levels and roles, no person) or the goals ("kpis": company
   * goals, department goals and every quarter's goals of a role, no mark). */
  async ofWorkspace(workspaceSlug: string, part: "structure" | "kpis"): Promise<TTeamosSetupFile> {
    return this.read<TTeamosSetupFile>(`${this.base(workspaceSlug)}${part}/file/`);
  }

  async intoWorkspace(
    workspaceSlug: string,
    part: "structure" | "kpis",
    file: TTeamosSetupFile
  ): Promise<TTeamosSetupResult> {
    return this.send<TTeamosSetupResult>("post", `${this.base(workspaceSlug)}${part}/file/`, file);
  }

  async ofDashboard(workspaceSlug: string, dashboardId: string): Promise<TTeamosSetupFile> {
    return this.read<TTeamosSetupFile>(`${this.base(workspaceSlug)}dashboards/${dashboardId}/file/`);
  }

  /** The file's dashboards, added as the person's own. */
  async dashboards(workspaceSlug: string, file: TTeamosSetupFile): Promise<TTeamosSetupResult> {
    return this.send<TTeamosSetupResult>("post", `${this.base(workspaceSlug)}dashboards/file/`, file);
  }
}

export const setupFileService = new TeamosSetupFileService();
