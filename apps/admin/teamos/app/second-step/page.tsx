/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { SecondStep } from "@/teamos/components/second-step";

/** /god-mode/second-step/: the code of a sign-in to God mode. */
export default function TeamosSecondStepPage() {
  return <SecondStep url="/api/teamos/instances/second-step/" signIn="/god-mode/" />;
}

export const meta = () => [{ title: "Two-factor sign-in" }];
