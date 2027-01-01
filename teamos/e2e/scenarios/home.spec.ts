/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import type { Page } from "@playwright/test";
import { expect, test } from "../fixtures";

/** Says in the person's profile whether they have closed Plane's welcome dialog, through Plane's own endpoint. */
const setClosed = (page: Page, closed: boolean) =>
  page.evaluate(async (value) => {
    const { csrf_token } = await (await fetch("/auth/get-csrf-token/")).json();
    const answer = await fetch("/api/users/me/tour-completed/", {
      method: "PATCH",
      credentials: "include",
      headers: { "Content-Type": "application/json", "X-CSRFToken": csrf_token },
      body: JSON.stringify({ is_tour_completed: value }),
    });
    return answer.status;
  }, closed);

/**
 * Plane opens a welcome dialog over Home ("Welcome to Plane, …", "Take a Product Tour") for a person who has not
 * closed it, as every new account has not. TeamOS leaves it out: Home shows at once. The setup makes its people with
 * the dialog closed, so the test says it is not, and puts that back for the scenarios that follow.
 */
test("Home opens without Plane's welcome dialog", async ({ scenario, signedIn }) => {
  const member = scenario.people.find((p) => p.plane_role === "member");
  if (!member) throw new Error(`${scenario.company.id} has no member.`);
  const page = await signedIn(member.key);
  await page.goto(`/${scenario.slug}/`);
  expect(await setClosed(page, false)).toBe(200);
  try {
    const profile = await page.evaluate(async () => (await fetch("/api/users/me/profile/")).json());
    expect(profile.is_tour_completed).toBe(false);

    await page.goto(`/${scenario.slug}/`);
    await expect(page.getByRole("heading", { name: new RegExp(`${member.first_name}`) })).toBeVisible();
    await expect(page.getByRole("button", { name: "Take a Product Tour" })).toHaveCount(0);
    await expect(page.getByText("No thanks, I will explore it myself")).toHaveCount(0);
  } finally {
    expect(await setClosed(page, true)).toBe(200);
  }
});
