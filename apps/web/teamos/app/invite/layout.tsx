/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { Outlet } from "react-router";

/** The page of the link in an invitation email, outside every workspace: who opens it may not have an account yet. */
export default function TeamosInviteLayout() {
  return <Outlet />;
}

export const meta = () => [{ title: "Your invitation" }];
