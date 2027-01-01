/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import type { ReactNode } from "react";
import { NotAuthorizedView } from "@/components/auth-screens/not-authorized-view";
import { useTeamosReadsOnlyOnceRead } from "@/teamos/components/permissions/read-only";

/**
 * What a member who only reads sees in place of a project's settings (ADR 0021): Plane's "not authorized" view.
 * Plane's project settings layout shows it for them (marked lines).
 */
export function TeamosNoProjectSettings() {
  return <NotAuthorizedView section="settings" isProjectView />;
}

/**
 * What Plane's project settings layout shows instead of the settings, or null to show them: nothing while the
 * person's access is being read (so a member never sees the settings flash), and "not authorized" for a member who
 * only reads.
 */
export const useTeamosProjectSettingsRefusal = (workspaceSlug: string | undefined): ReactNode => {
  const readsOnly = useTeamosReadsOnlyOnceRead(workspaceSlug);
  if (readsOnly === undefined) return <div className="size-full" />;
  return readsOnly ? <TeamosNoProjectSettings /> : null;
};
