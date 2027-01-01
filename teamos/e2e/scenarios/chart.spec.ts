/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import type { Page } from "@playwright/test";
import { expect, test } from "../fixtures";
import type { Company, Scenario, ScenarioPerson } from "../fixtures";

const companies = join(import.meta.dirname, "..", "companies");
const KEYS = [
  ...new Set(
    readdirSync(companies)
      .filter((name) => name.endsWith(".json"))
      .flatMap((name) => (JSON.parse(readFileSync(join(companies, name), "utf8")) as Company).people.map((p) => p.key))
  ),
];

type CompanyRole = { name: string; department: string; reports_to?: string };

const fullName = (person: ScenarioPerson) => `${person.first_name} ${person.last_name ?? ""}`.trim();
const roles = (scenario: Scenario) => scenario.company.roles as CompanyRole[];
/** Who holds a role in the company setup. */
const holder = (scenario: Scenario, role: string | undefined) => scenario.people.find((p) => role && p.role === role);
/** Who a person reports to: whoever holds the role their role reports to. */
const managerOf = (scenario: Scenario, person: ScenarioPerson) =>
  holder(scenario, roles(scenario).find((role) => role.name === person.role)?.reports_to);
/** The person's role, as the company setup has it. */
const roleIn = (scenario: Scenario, person: ScenarioPerson) => roles(scenario).find((r) => r.name === person.role)!;
/** How many managers are above a person. */
const managersAbove = (scenario: Scenario, person: ScenarioPerson) => {
  let count = 0;
  for (let m = managerOf(scenario, person); m; m = managerOf(scenario, m)) count += 1;
  return count;
};

/** Opens My chart, a tab of the People page. */
async function openChart(page: Page, scenario: Scenario) {
  await page.goto(`/${scenario.slug}/teamos/people/`);
  const item = page.getByRole("navigation", { name: "People" }).getByRole("link", { name: "My chart", exact: true });
  await item.click();
  await expect(page).toHaveURL(new RegExp(`/${scenario.slug}/teamos/chart/?$`));
  await expect(item).toHaveAttribute("aria-current", "page");
  await expect(page.getByRole("heading", { level: 1, name: "People" })).toBeVisible();
  return page.getByRole("tree", { name: "Org chart" });
}

/** The card the chart is centred on. */
const centred = (page: Page) => page.locator('[aria-current="true"]');

/**
 * Each person opens My chart centred on themselves, with their manager above and their direct reports
 * below; someone outside the chart is told so and sees it from the top.
 */
for (const key of KEYS) {
  test(`My chart, as ${key}`, async ({ scenario, signedIn }) => {
    test.skip(!scenario.company.people.some((p) => p.key === key), `${scenario.company.id} has no ${key}`);
    const person = scenario.person(key);
    const page = await signedIn(key);

    const tree = await openChart(page, scenario);
    const centreOn = (p: ScenarioPerson) => tree.getByRole("button", { name: `Centre the chart on ${fullName(p)}` });
    await expect(page.getByRole("button", { name: "Centre on me" })).toBeDisabled();
    if (!person.role) {
      await expect(
        page.getByRole("status").filter({ hasText: "You are not in the org chart, so it is shown from the top." })
      ).toBeVisible();
      const top = holder(scenario, roles(scenario).find((role) => !role.reports_to)?.name);
      if (!top) throw new Error(`${scenario.company.id} has nobody at the top of its chart.`);
      await expect(centred(page)).toContainText(fullName(top));
      return;
    }
    await expect(centred(page)).toContainText(`${fullName(person)} (you)`);
    await expect(centred(page)).toContainText(person.role);
    await expect(centred(page).getByRole("link", { name: "Profile" })).toHaveAttribute(
      "href",
      new RegExp(`/${scenario.slug}/teamos/people/[0-9a-f-]+/$`)
    );
    const manager = managerOf(scenario, person);
    if (manager) await expect(centreOn(manager)).toBeVisible();
    const reports = scenario.people.filter((p) => p.role && managerOf(scenario, p)?.key === key);
    await Promise.all(reports.map((report) => expect(centreOn(report)).toBeVisible()));
  });
}

/**
 * From the bottom of the chart: View up shows the next manager, a name centres the chart on them (a
 * department starts under them in its own box), View down reaches back to the reader, Centre on me
 * returns, and an address of someone not in the chart says so.
 */
test("My chart, up, down and centred on someone", async ({ scenario, signedIn }) => {
  const person = scenario.people
    .filter((p) => p.role)
    .toSorted((a, b) => managersAbove(scenario, b) - managersAbove(scenario, a))[0];
  test.skip(!person || managersAbove(scenario, person) < 2, `${scenario.company.id} has no chart two managers deep`);
  const manager = managerOf(scenario, person)!;
  const top = managerOf(scenario, manager)!;
  const page = await signedIn(person.key);
  const tree = await openChart(page, scenario);
  const centreOn = (p: ScenarioPerson) => tree.getByRole("button", { name: `Centre the chart on ${fullName(p)}` });

  await expect(centreOn(manager)).toBeVisible();
  await expect(centreOn(top)).toHaveCount(0);
  await page.getByRole("button", { name: "View up" }).click();
  await expect(page).toHaveURL(/[?&]up=2(&|$)/);
  await expect(centreOn(top)).toBeVisible();
  if (managersAbove(scenario, person) === 2) await expect(page.getByRole("button", { name: "View up" })).toBeDisabled();

  await centreOn(top).click();
  await expect(page).toHaveURL(/[?&]focus=[0-9a-f-]+&up=1&down=1$/);
  await expect(centred(page)).toContainText(fullName(top));
  await expect(centreOn(person)).toHaveCount(0);
  const topRole = roles(scenario).find((role) => role.name === top.role)!;
  const other = roles(scenario).find(
    (role) => role.reports_to === topRole.name && role.department !== topRole.department
  );
  if (other) await expect(tree.getByText(other.department, { exact: true })).toBeVisible();

  await page.getByRole("button", { name: "View down" }).click();
  await expect(centreOn(person)).toBeVisible();

  await page.getByRole("button", { name: "Centre on me" }).click();
  await expect(centred(page)).toContainText(`${fullName(person)} (you)`);
  await expect(page.getByRole("button", { name: "Centre on me" })).toBeDisabled();

  await page.goto(`/${scenario.slug}/teamos/chart/?focus=00000000-0000-0000-0000-000000000000`);
  await expect(
    page.getByRole("status").filter({ hasText: "The person in this address is not in the org chart today." })
  ).toBeVisible();
  await expect(centred(page)).toContainText(fullName(person));
  await centred(page).getByRole("link", { name: "Profile" }).click();
  await expect(page.getByRole("heading", { level: 1, name: fullName(person) })).toBeVisible();
});

/** A person's box on My chart. */
const box = (tree: ReturnType<Page["getByRole"]>, name: string) =>
  tree.getByRole("treeitem", { name: new RegExp(`^${name.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")},`) });

/**
 * The instance admin moves someone on My chart: a person two managers deep is dragged onto their manager's
 * manager, in another department, which needs a role there; it is confirmed after the server's check and redrawn;
 * then, from their side panel, they go back under their manager, in the role they had. Branches fold and unfold, and the chart fits the screen.
 */
test("My chart, moving a person", async ({ scenario, signedIn }) => {
  const editor = scenario.people.find((p) => p.instance_admin);
  const person = scenario.people.find((p) => p.role && managersAbove(scenario, p) >= 2);
  test.skip(!editor || !person, `${scenario.company.id} has no instance admin, or no chart two managers deep`);
  const manager = managerOf(scenario, person!)!;
  const top = managerOf(scenario, manager)!;
  const roleOf = (who: ScenarioPerson) => roleIn(scenario, who);
  const page = await signedIn(editor!.key);
  await openChart(page, scenario);
  const topId = await page.evaluate(
    async ({ slug, name }) => {
      const answer = await fetch(`/api/teamos/workspaces/${slug}/chart/`, { credentials: "include" });
      const chart = (await answer.json()) as { people: { id: string; full_name: string }[] };
      return chart.people.find((p) => p.full_name === name)?.id;
    },
    { slug: scenario.slug, name: fullName(top) }
  );
  expect(topId).toBeTruthy();
  await page.goto(`/${scenario.slug}/teamos/chart/?focus=${topId}&up=0&down=2`);
  const tree = page.getByRole("tree", { name: "Org chart" });
  // A department's own box over those where it starts is a level of the tree too, so levels are compared.
  const level = async (name: string) => Number(await box(tree, name).getAttribute("aria-level"));
  await expect(box(tree, fullName(person!))).toBeVisible();
  const was = await level(fullName(person!));
  expect(was).toBeGreaterThan(await level(fullName(manager)));

  await page.getByRole("button", { name: "Collapse all" }).click();
  await expect(box(tree, fullName(person!))).toHaveCount(0);
  await page.getByRole("button", { name: "Expand all" }).click();
  await page.getByRole("button", { name: "Fit to screen" }).click();
  await expect(box(tree, fullName(person!))).toBeVisible();

  // Dragged onto their manager's manager, who is in another department: they would need a role there, and it has none.
  await box(tree, fullName(person!)).dragTo(box(tree, fullName(top)));
  const confirm = page.getByRole("dialog", { name: "Change their manager?" });
  await expect(confirm).toContainText(`so ${fullName(person!)} moves to ${roleOf(top).department} too`);
  await expect(confirm).toContainText(`${roleOf(top).department} has no active role below ${fullName(top)}'s level.`);
  await confirm.getByRole("button", { name: "Cancel" }).click();
  await expect(confirm).toHaveCount(0);

  // With a role there, the dialog offers it; then the server's answer, and the chart redraws them there.
  const assistant = `Assistant ${Date.now().toString(36)}`;
  const base = `/api/teamos/workspaces/${scenario.slug}/structure/`;
  const added = await page.evaluate(
    async ({ where, name, above, like }) => {
      const read = await fetch(where, { credentials: "include" });
      const all = (await read.json()) as {
        roles: { id: string; name: string; department_id: string; level_id: string }[];
      };
      const boss = all.roles.find((r) => r.name === above)!;
      const answer = await fetch(`${where}roles/`, {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          name,
          department_id: boss.department_id,
          level_id: all.roles.find((r) => r.name === like)!.level_id,
          reports_to_role_id: boss.id,
        }),
      });
      return { status: answer.status, id: ((await answer.json()) as { id: string }).id };
    },
    { where: base, name: assistant, above: top.role!, like: person!.role! }
  );
  expect(added.status).toBe(201);
  await page.reload();
  await box(tree, fullName(person!)).dragTo(box(tree, fullName(top)));
  await expect(confirm.getByRole("combobox", { name: `Role in ${roleOf(top).department}` })).toContainText(assistant);
  await expect(confirm).toContainText(
    `${fullName(person!)} will report to ${fullName(top)} instead of ${fullName(manager)}.`
  );
  await confirm.getByRole("button", { name: "Move" }).click();
  await expect(confirm).toHaveCount(0);
  await expect.poll(() => level(fullName(person!))).toBeLessThan(was);
  const panel = page.getByRole("complementary", { name: `The person ${fullName(person!)}` });
  await expect(panel).toContainText(`Manager${fullName(top)}`);

  // From the side panel: back under their manager, in the role they had.
  await panel.getByRole("combobox", { name: "Move under" }).click();
  await page.getByRole("option", { name: fullName(manager) }).click();
  await panel.getByRole("button", { name: "Move…" }).click();
  await confirm.getByRole("combobox", { name: `Role in ${roleOf(manager).department}` }).click();
  await page.getByRole("option", { name: new RegExp(`^${person!.role} ·`) }).click();
  await expect(confirm).toContainText(
    `${fullName(person!)} will report to ${fullName(manager)} instead of ${fullName(top)}.`
  );
  await confirm.getByRole("button", { name: "Move" }).click();
  await expect(confirm).toHaveCount(0);
  await expect.poll(() => level(fullName(person!))).toBe(was);
  const removed = await page.evaluate(
    async (where) => (await fetch(where, { method: "DELETE", credentials: "include" })).ok,
    `${base}roles/${added.id}/`
  );
  expect(removed).toBe(true);

  // Dropped under someone of another department, they would take a role there: the dialog offers one. Cancelled.
  const elsewhere = scenario.people.find((p) => {
    const role = roles(scenario).find((r) => r.name === p.role);
    const mine = roles(scenario).find((r) => r.name === person!.role);
    return role && mine && role.department !== mine.department && managerOf(scenario, p)?.key === top.key;
  });
  if (elsewhere && (await box(tree, fullName(elsewhere)).count())) {
    await box(tree, fullName(person!)).dragTo(box(tree, fullName(elsewhere)));
    if (await confirm.isVisible()) {
      await expect(confirm).toContainText(`so ${fullName(person!)} moves to`);
      await confirm.getByRole("button", { name: "Cancel" }).click();
    }
  }
});
