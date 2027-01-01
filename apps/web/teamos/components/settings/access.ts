/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { EUserPermissions } from "@plane/constants";
import { useUserPermissions } from "@/hooks/store/user";
import { useInstanceAdminsAnswer } from "@/teamos/components/members/instance-admin";

/** The workspace settings an admin who is not the super user opens: Members only (settings_guard.py). */
const FOR_OTHER_ADMINS = new Set(["/settings/members"]);

/**
 * Which of Plane's workspace settings pages the reader may open, by their href ("/settings", "/settings/members").
 * An admin of the workspace who is not the super user (the instance admin) has Members only, and the server refuses
 * them the others. Members and guests keep what Plane gives them.
 *
 * - `shown(href)`: for the sidebar. While it is not known yet whether an admin is the super user, only Members shows.
 * - `allowed(href)`: for the page itself; while it is not known, Plane's own rule stands (the server refuses anyway).
 * - `landing(href)`: where to go instead of a page they may not open: Members, for the General page they land on.
 */
export function useTeamosSettingsAccess(workspaceSlug: string | undefined) {
  const slug = workspaceSlug ?? "";
  const answer = useInstanceAdminsAnswer(slug);
  const { getWorkspaceRoleByWorkspaceSlug } = useUserPermissions();
  const isAdmin = getWorkspaceRoleByWorkspaceSlug(slug) === EUserPermissions.ADMIN;
  const limited = isAdmin && answer?.is_super_user === false;
  const unknown = isAdmin && answer === undefined;
  const ok = (href: string) => FOR_OTHER_ADMINS.has(href);
  return {
    shown: (href: string) => !(limited || unknown) || ok(href),
    allowed: (href: string) => !limited || ok(href),
    landing: (href: string) => (limited && href === "/settings" ? `/${slug}/settings/members` : null),
  };
}
