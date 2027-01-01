/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { useParams } from "next/navigation";
import useSWR from "swr";
import { EUserPermissions } from "@plane/constants";
import { useUserPermissions } from "@/hooks/store/user";
import { useTeamosAccess } from "@/teamos/hooks/use-teamos";

export { TEAMOS_READS } from "./refuses";

/**
 * Reads the signed-in person's access to the workspace, once (the sidebar reads it under the same key), so a page
 * without the main sidebar, such as a project's settings, knows it too.
 */
const useTeamosAccessRead = (workspaceSlug: string | undefined) => {
  const access = useTeamosAccess();
  useSWR(workspaceSlug ? `TEAMOS_ACCESS_${workspaceSlug}` : null, () => access.fetchAccess(workspaceSlug ?? ""), {
    revalidateIfStale: false,
    revalidateOnFocus: false,
    shouldRetryOnError: false,
  });
  return access;
};

/** Whether the signed-in person only reads in this workspace (false until their access is read). */
export const useTeamosReadsOnly = (workspaceSlug: string | undefined): boolean => {
  const { readsOnly } = useTeamosAccessRead(workspaceSlug);
  return !!workspaceSlug && readsOnly(workspaceSlug);
};

/** Whether the person only reads: undefined while their access is being read (false if it could not be read). */
export const useTeamosReadsOnlyOnceRead = (workspaceSlug: string | undefined): boolean | undefined => {
  const { readsOnly, getAccess, getError } = useTeamosAccessRead(workspaceSlug);
  if (!workspaceSlug) return false;
  if (!getAccess(workspaceSlug)) return getError(workspaceSlug) ? false : undefined;
  return readsOnly(workspaceSlug);
};

/**
 * Whether the person only reads but may still change a work item's status in this project: a member or admin of
 * the project (Plane lets a guest of a project change only their own work items, and the controls already know
 * that). The status pickers that Plane disables for a read-only view use it to stay on.
 */
export const useTeamosStatusOnly = (projectId: string | undefined | null): boolean => {
  const { workspaceSlug: slug } = useParams();
  const workspaceSlug = slug?.toString();
  const readsOnly = useTeamosReadsOnly(workspaceSlug);
  const { getProjectRoleByWorkspaceSlugAndProjectId } = useUserPermissions();
  if (!readsOnly || !workspaceSlug || !projectId) return false;
  const role = getProjectRoleByWorkspaceSlugAndProjectId(workspaceSlug, projectId);
  return role !== undefined && Number(role) >= EUserPermissions.MEMBER;
};
