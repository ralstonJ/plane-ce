/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import type { TAuthenticatorApp } from "@/teamos/components/second-step";
import { TeamosAPIService } from "./api.service";

/** The signed-in person's two-factor sign-in (plane/teamos/two_factor_views.py). */
export type TMyTwoFactor = {
  on: boolean;
  required: boolean;
  recovery_codes_left: number;
  browsers: number;
  /** New ones, in the answer that made them only. */
  recovery_codes?: string[];
};

const URL = "/api/teamos/two-factor/";

export class TeamosTwoFactorService extends TeamosAPIService {
  async mine(): Promise<TMyTwoFactor> {
    return this.read<TMyTwoFactor>(URL);
  }

  async start(): Promise<{ app: TAuthenticatorApp }> {
    return this.send<{ app: TAuthenticatorApp }>("post", URL, { action: "start" });
  }

  async change(
    action: "confirm" | "recovery_codes" | "forget_browsers" | "turn_off",
    codes: { code?: string; current?: string } = {}
  ): Promise<TMyTwoFactor> {
    return this.send<TMyTwoFactor>("post", URL, { action, ...codes });
  }
}
