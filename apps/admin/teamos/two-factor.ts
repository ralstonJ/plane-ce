/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import useSWR from "swr";
import { API_BASE_URL } from "@plane/constants";
import { call } from "./people";

/** GET /api/teamos/instances/two-factor/ (apps/api/plane/teamos/two_factor_views.py). */
export type TInstanceTwoFactor = {
  required: boolean;
  people: {
    id: string;
    email: string;
    name: string;
    is_instance_admin: boolean;
    on: boolean;
    can_reset: boolean;
  }[];
};

const TWO_FACTOR_URL = `${API_BASE_URL}/api/teamos/instances/two-factor/`;

export const useInstanceTwoFactor = () =>
  useSWR<TInstanceTwoFactor, Error>(TWO_FACTOR_URL, () => call<TInstanceTwoFactor>(TWO_FACTOR_URL));

/** Requires it of everyone or not, or resets one person's. The answer is how things are now. */
export const changeTwoFactor = (change: { required: boolean } | { reset: string }) =>
  call<TInstanceTwoFactor>(TWO_FACTOR_URL, change);
