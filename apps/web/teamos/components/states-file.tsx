/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { observer } from "mobx-react";
import { EUserPermissions, EUserPermissionsLevel } from "@plane/constants";
import { useProject } from "@/hooks/store/use-project";
import { useProjectState } from "@/hooks/store/use-project-state";
import { useUserPermissions } from "@/hooks/store/user";
import { ExportButton, ImportButton } from "@/teamos/components/setup-file";
import { setupFileService } from "@/teamos/services/setup-file.service";

/**
 * "Export" and "Import" on Plane's States page of a project (apps/api/plane/teamos/setup_file.py): the project's
 * states as a JSON file, and such a file's states added to this project: those it lacks, by name, after its own.
 * For an admin of the project, who adds a state on that page. After an import that added one, Plane's list of
 * states is read again.
 */
export const TeamosStatesFile = observer(function TeamosStatesFile({
  workspaceSlug,
  projectId,
}: {
  workspaceSlug: string;
  projectId: string;
}) {
  const { currentProjectDetails } = useProject();
  const { fetchProjectStates } = useProjectState();
  const { allowPermissions } = useUserPermissions();
  const isAdmin = allowPermissions([EUserPermissions.ADMIN], EUserPermissionsLevel.PROJECT, workspaceSlug, projectId);
  if (!isAdmin) return null;
  return (
    <div className="flex flex-wrap gap-2">
      <ExportButton
        what="the states"
        fileName={`${currentProjectDetails?.identifier ?? "project"}-states`}
        onExport={() => setupFileService.ofProject(workspaceSlug, projectId, "states")}
      />
      <ImportButton
        what="states"
        onImport={(file) => setupFileService.intoProject(workspaceSlug, projectId, "states", file)}
        onDone={() => void fetchProjectStates(workspaceSlug, projectId)}
      />
    </div>
  );
});
