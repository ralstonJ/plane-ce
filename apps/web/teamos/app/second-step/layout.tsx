/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { Outlet } from "react-router";

/** The page that asks for the second step of sign-in, outside every other: nobody is signed in yet. */
export default function TeamosSecondStepLayout() {
  return <Outlet />;
}
