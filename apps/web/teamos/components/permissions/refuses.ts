/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { EUserPermissions, EUserPermissionsLevel } from "@plane/constants";
import type { TUserPermissionsLevel } from "@plane/constants";
import type { ITeamosAccessStore } from "@/teamos/store/access.store";

/**
 * A member (or guest) of the workspace who only reads (`reads_only` from GET …/me/, the backend's
 * MEMBERS_ONLY_READ, ADR 0021, off since ADR 0026) sees projects, their cycles, modules, views and work items read-only, and
 * changes a work item's status, as the server allows them (member_guard.py).
 *
 * Plane's own checks ask `allowPermissions([ADMIN, MEMBER], PROJECT)` before showing a control that changes
 * something, and `[ADMIN, MEMBER, GUEST]` to show what a guest may see too. So one marked line in Plane's
 * permission store (`teamosRefuses`) refuses that reader every project-level check that leaves guests out. The
 * few such checks that are about seeing, not changing (Cycles and Modules in the project's navigation), add
 * `TEAMOS_READS` to their list, which no real role equals, and so still pass.
 */
export const TEAMOS_READS = 1 as EUserPermissions;

/**
 * And the other way: a workspace-level check that Plane also uses to show its navigation (`[ADMIN, MEMBER]`),
 * where it is about adding something (a project, a work item), adds `TEAMOS_WRITES`, so that reader is refused it.
 */
export const TEAMOS_WRITES = 2 as EUserPermissions;

export function teamosRefuses(
  access: ITeamosAccessStore,
  workspaceSlug: string | undefined,
  level: TUserPermissionsLevel,
  allowed: number[]
): boolean {
  if (!workspaceSlug) return false;
  if (allowed.includes(TEAMOS_WRITES)) return access.readsOnly(workspaceSlug);
  if (level !== EUserPermissionsLevel.PROJECT) return false;
  if (allowed.includes(EUserPermissions.GUEST) || allowed.includes(TEAMOS_READS)) return false;
  return access.readsOnly(workspaceSlug);
}
