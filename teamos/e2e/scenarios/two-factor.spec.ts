/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { createHmac, randomBytes } from "node:crypto";
import type { Page } from "@playwright/test";
import { expect, test } from "../fixtures";

/** The code an authenticator app shows for this key, now or in the next half minute (RFC 6238). */
function codeOf(key: string, ahead = 0) {
  const alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567";
  const bits = [...key.replaceAll(" ", "")].map((c) => alphabet.indexOf(c).toString(2).padStart(5, "0")).join("");
  const secret = Buffer.from((bits.match(/.{8}/g) ?? []).map((byte) => parseInt(byte, 2)));
  const step = Buffer.alloc(8);
  step.writeBigUInt64BE(BigInt(Math.floor(Date.now() / 30_000) + ahead));
  const digest = createHmac("sha1", secret).update(step).digest();
  const offset = digest[19]! & 15;
  return String((digest.readUInt32BE(offset) & 0x7fffffff) % 1_000_000).padStart(6, "0");
}

const keyOn = async (page: Page) => (await page.locator("code").first().textContent()) ?? "";

/**
 * A person turns two-factor sign-in on in Profile › Security, and their next sign-in asks for a code before it lets
 * them in (ADR 0028). God mode's switch is only looked at: it is the whole installation's, and the other companies'
 * scenarios sign in beside this one.
 */
test("Two-factor sign-in asks for the app's code after the password", async ({
  browser,
  baseURL,
  scenario,
  signedIn,
}) => {
  const member = scenario.people.find((p) => p.plane_role === "member");
  if (!member) throw new Error(`${scenario.company.id} has no member.`);
  const password = `Aa1!${randomBytes(12).toString("hex")}`;

  const page = await signedIn(member.key);
  await page.goto("/settings/profile/security/");
  const section = page.getByRole("region", { name: "Two-factor sign-in" });
  await section.getByRole("button", { name: "Turn on" }).click();
  await expect(section.getByRole("img", { name: "QR code for your authenticator app" })).toBeVisible();
  const key = await keyOn(page);
  await section.getByLabel("The 6-digit code the new app shows").fill(codeOf(key));
  await section.getByRole("button", { name: "Confirm" }).click();
  await expect(section.getByRole("listitem")).toHaveCount(10);
  const recovery = (await section.getByRole("listitem").first().textContent()) ?? "";
  await section.getByRole("button", { name: "I saved them" }).click();
  await expect(section.getByText("Recovery codes left: 10")).toBeVisible();

  const set = await page.evaluate(async (value) => {
    const { csrf_token } = await (await fetch("/auth/get-csrf-token/")).json();
    const answer = await fetch("/auth/set-password/", {
      method: "POST",
      credentials: "include",
      headers: { "Content-Type": "application/json", "X-CSRFToken": csrf_token },
      body: JSON.stringify({ password: value }),
    });
    return answer.status;
  }, password);
  expect(set).toBe(200);

  const context = await browser.newContext({ baseURL });
  try {
    const signIn = await context.newPage();
    await signIn.goto("/");
    await signIn.getByRole("textbox", { name: "Email" }).fill(member.email);
    await signIn.getByRole("button", { name: "Continue" }).click();
    await signIn.locator('input[name="password"]').fill(password);
    await signIn.keyboard.press("Enter");
    await expect(signIn).toHaveURL(/\/accounts\/second-step\/?$/);
    await expect(signIn.getByRole("heading", { name: "Enter your sign-in code" })).toBeVisible();
    const me = () => signIn.evaluate(async () => (await fetch("/api/users/me/")).status);
    expect(await me()).toBe(401);

    await signIn.getByLabel("Code", { exact: true }).fill("nonsense");
    await signIn.getByRole("button", { name: "Continue" }).click();
    await expect(signIn.getByRole("alert")).toContainText("That code isn't right");
    expect(await me()).toBe(401);
    await signIn.getByLabel("Code", { exact: true }).fill(recovery);
    await signIn.getByRole("button", { name: "Continue" }).click();
    await expect(signIn).not.toHaveURL(/second-step/);
    expect(await me()).toBe(200);
  } finally {
    await context.close();
  }

  const god = await signedIn("admin", "god-mode");
  await god.goto("/god-mode/two-factor/");
  await expect(god.getByRole("switch", { name: "Require two-factor sign-in for everyone" })).not.toBeChecked();
  await god.getByLabel(/^People/).fill(member.email);
  await expect(god.getByRole("listitem").filter({ hasText: member.email })).toContainText("On");
  await god.getByRole("button", { name: /^Reset two-factor sign-in of/ }).click();
  await god.getByRole("button", { name: "Reset", exact: true }).click();
  await expect(god.getByRole("listitem").filter({ hasText: member.email })).toContainText("Off");
});
