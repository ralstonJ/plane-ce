/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import useSWR from "swr";
import { useUser } from "@/hooks/store/user";
import { UserService } from "@/services/user.service";

const userService = new UserService();

/** Why the first and last name are not changed in profile settings, as the server says (ADR 0024). */
export const TEAMOS_NAME_LOCKED =
  "Your name comes from the company's org chart. Whoever keeps the chart changes it on your page under People.";

/**
 * Whether Plane's profile settings show the first and last name read-only: once the account has a name, only the
 * instance admin changes their own there (apps/api/plane/teamos/names.py). Locked while the answer is read, so the
 * fields never open for a moment.
 */
export function useTeamosNamesLocked(): boolean {
  const { data: user } = useUser();
  const named = Boolean(user?.first_name?.trim());
  const { data } = useSWR(named ? "TEAMOS_INSTANCE_ADMIN_STATUS" : null, () =>
    userService.currentUserInstanceAdminStatus()
  );
  if (!named) return false;
  return data?.is_instance_admin !== true;
}
