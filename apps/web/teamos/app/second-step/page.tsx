/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { SecondStep } from "@/teamos/components/second-step";

/** /accounts/second-step/: the code of a sign-in to the web app, or to a public board. */
export default function TeamosSecondStepPage() {
  return <SecondStep url="/api/teamos/second-step/" signIn="/" />;
}

export const meta = () => [{ title: "Two-factor sign-in" }];
