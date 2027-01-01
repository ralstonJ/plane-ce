/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import type { Page } from "@playwright/test";
import { expect, isCurrentCompanyPage, openCompanyPage, test } from "../fixtures";
import type { Company, Scenario, ScenarioPerson } from "../fixtures";

const companies = join(import.meta.dirname, "..", "companies");
const KEYS = [
  ...new Set(
    readdirSync(companies)
      .filter((name) => name.endsWith(".json"))
      .flatMap((name) => (JSON.parse(readFileSync(join(companies, name), "utf8")) as Company).people.map((p) => p.key))
  ),
];

type Named = { name: string; rank?: number };

/** Only the instance admin edits the org chart (permissions.py), whatever their role. */
const mayEdit = (person: ScenarioPerson) => person.instance_admin === true;

/** What the page says to someone who may not edit the chart, as our API words it (permissions.py). */
const refusal =
  "You may not edit the org chart: only the instance admin changes its levels, departments, roles and people.";

/** Opens Org structure from the nine-dot menu on Plane's top bar; an editor then opens one of its tabs (Roles is
 * the first). */
async function openStructure(page: Page, scenario: Scenario, tab = "Roles") {
  await page.goto(`/${scenario.slug}/teamos/`);
  await openCompanyPage(page, "Org structure");
  await expect(page).toHaveURL(new RegExp(`/${scenario.slug}/teamos/structure/?$`));
  expect(await isCurrentCompanyPage(page, "Org structure")).toBe(true);
  await expect(page.getByRole("heading", { level: 1, name: "Org structure" })).toBeVisible();
  if (tab !== "Roles") await page.getByRole("tab", { name: tab }).click();
  return page.getByRole("region", { name: tab });
}

/** A role's box in Structure's chart. */
const box = (tree: ReturnType<Page["getByRole"]>, name: string) =>
  tree.getByRole("treeitem", { name: new RegExp(`^${name.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")},`) });

/** The first column of a part's table, row by row. */
const firstColumn = (part: ReturnType<Page["getByRole"]>) => part.locator("tbody tr > :first-child");

/**
 * Each person reads the company's roles as reporting lines, each role in a box under the role it reports
 * to, with who holds it. Only the instance admin, who alone edits the org chart, has the other parts (levels, departments,
 * permissions, logs) as tabs and the buttons to change them; the others have the Roles part alone, are
 * told why, and an address of another part opens Roles.
 */
for (const key of KEYS) {
  test(`Org structure, as ${key}`, async ({ scenario, signedIn }) => {
    test.skip(!scenario.company.people.some((p) => p.key === key), `${scenario.company.id} has no ${key}`);
    const person = scenario.person(key);
    const page = await signedIn(key);

    const roles = await openStructure(page, scenario);
    const lines = roles.getByRole("tree", { name: "Reporting lines" });
    const companyRoles = scenario.company.roles as (Named & { department: string; reports_to?: string })[];
    await Promise.all(companyRoles.map((role) => expect(lines).toContainText(role.name)));
    // A role that reports to another sits under it; its side panel says so.
    const reporting = companyRoles.find((role) => role.reports_to);
    if (reporting) {
      await box(lines, reporting.name).click();
      const panel = roles.getByRole("complementary", { name: `The role ${reporting.name}` });
      await expect(panel).toContainText(`Reports to${reporting.reports_to}`);
      await expect(panel.getByRole("combobox", { name: "Move under" })).toHaveCount(mayEdit(person) ? 1 : 0);
    }
    // Where a role's department is not that of the role it reports to, a box of the department's own is over it.
    const departmentOf = (name?: string) => companyRoles.find((role) => role.name === name)?.department;
    const starts = companyRoles.find((r) => r.reports_to && r.department !== departmentOf(r.reports_to));
    const above = companyRoles.find((role) => role.name === starts?.reports_to);
    if (starts && above) {
      const level = async (name: string) => Number(await box(lines, name).getAttribute("aria-level"));
      const department = lines.getByRole("treeitem", { name: `${starts.department}, department`, exact: true });
      await expect(department).toHaveCount(1);
      const at = await level(above.name);
      expect(Number(await department.getAttribute("aria-level"))).toBe(at + 1);
      expect(await level(starts.name)).toBe(at + 2);
      // Folding it hides its roles; it is not a role, so clicking it opens no side panel.
      await lines.getByRole("button", { name: `Collapse the branch under ${starts.department}`, exact: true }).click();
      await expect(box(lines, starts.name)).toHaveCount(0);
      await lines.getByRole("button", { name: `Expand the branch under ${starts.department}`, exact: true }).click();
      await expect(box(lines, starts.name)).toBeVisible();
      await department.click();
      await expect(roles.getByRole("complementary")).toHaveCount(0);
    }
    await expect(roles.getByText("Drag the background to move around", { exact: false })).toBeVisible();

    if (!mayEdit(person)) {
      await expect(page.getByText(refusal)).toBeVisible();
      await expect(page.getByRole("tablist")).toHaveCount(0);
      await expect(page.getByRole("button", { name: "Add a role" })).toHaveCount(0);
      await page.goto(`/${scenario.slug}/teamos/structure/?part=logs`);
      await expect(page.getByRole("region", { name: "Roles" })).toBeVisible();
      await expect(page.getByRole("region", { name: "Logs" })).toHaveCount(0);
      return;
    }
    await expect(page.getByText("You may not edit the org chart")).toHaveCount(0);
    await expect(page.getByRole("tab")).toHaveText(["Roles", "Levels", "Departments", "Permissions", "Logs"]);
    await expect(page.getByRole("tab", { name: "Roles" })).toHaveAttribute("aria-selected", "true");

    await page.getByRole("tab", { name: "Levels" }).click();
    const levels = page.getByRole("region", { name: "Levels" });
    const ladder = (scenario.company.levels as Named[]).toSorted((a, b) => (a.rank ?? 0) - (b.rank ?? 0));
    await expect(firstColumn(levels)).toHaveText(ladder.map((level) => level.name));
    await expect(page.getByRole("button", { name: "Add a level" })).toBeVisible();

    await page.getByRole("tab", { name: "Departments" }).click();
    const departments = page.getByRole("region", { name: "Departments" });
    const names = (scenario.company.departments as Named[]).map((d) => d.name);
    await expect(firstColumn(departments)).toHaveText(names.toSorted((a, b) => a.localeCompare(b)));
  });
}

/**
 * Someone who may edit the chart (the company's HR officer, else its admin) adds a level, a department
 * and a role, changes a permission, is refused with the reason when a level still has a role on it, and
 * removes all three again.
 */
test("Org structure, changed by an editor", async ({ scenario, signedIn }) => {
  const editor = scenario.people.find((p) => mayEdit(p));
  if (!editor) throw new Error(`${scenario.company.id} has no instance admin, who alone edits the org chart.`);
  const page = await signedIn(editor.key);
  // A retry runs in the same workspace, so the names differ each time.
  const tag = Date.now().toString(36);
  const level = `Trainee ${tag}`;
  const department = `Projects ${tag}`;
  const role = `Project Lead ${tag}`;

  const levels = await openStructure(page, scenario, "Levels");
  await page.getByRole("button", { name: "Add a level" }).click();
  await page.getByLabel("Level name").fill(level);
  await page.getByRole("button", { name: "Add the level" }).click();
  await expect(firstColumn(levels).last()).toHaveText(level);

  // Logs: the change is the newest of the chart's, made by the editor, under the name Plane shows for
  // them (their display name; the scenario's users have their email's first part, as Plane's sign-up gives).
  await page.getByRole("tab", { name: "Logs" }).click();
  const newest = page.getByRole("region", { name: "Logs" }).locator("tbody tr").first();
  await expect(newest).toContainText(`Added the level "${level}"`);
  await expect(newest.getByRole("cell").nth(1)).toHaveText(editor.email.split("@")[0]);

  await page.getByRole("tab", { name: "Departments" }).click();
  const departments = page.getByRole("region", { name: "Departments" });
  await page.getByRole("button", { name: "Add a department" }).click();
  await page.getByLabel("Department name").fill(department);
  await page.getByRole("button", { name: "Add the department" }).click();
  await expect(departments.getByRole("row", { name: new RegExp(department) })).toBeVisible();

  await page.getByRole("tab", { name: "Roles" }).click();
  const roles = page.getByRole("region", { name: "Roles" });
  // The list is where a role is edited and deleted; the view stays when the tab changes.
  await roles.getByRole("button", { name: "List" }).click();
  await page.getByRole("button", { name: "Add a role" }).click();
  const dialog = page.getByRole("dialog", { name: "Add a role" });
  await dialog.getByLabel("Role (job title)").fill(role);
  await dialog.getByRole("combobox", { name: "Department" }).click();
  await page.getByRole("option", { name: department, exact: true }).click();
  // The new level is the bottom one, which the form chooses first.
  await expect(dialog.getByRole("combobox", { name: "Level" })).toHaveText(level);
  await dialog.getByRole("button", { name: "Add the role" }).click();
  await expect(dialog).toHaveCount(0);
  const row = roles.getByRole("row", { name: new RegExp(role) });
  // The first role of a department leads it.
  await expect(row).toContainText("Lead role");
  // In the chart it is a top: it reports to no role.
  await roles.getByRole("button", { name: "Reporting lines" }).click();
  await expect(box(roles.getByRole("tree", { name: "Reporting lines" }), role)).toHaveAttribute("aria-level", "1");
  await roles.getByRole("button", { name: "List" }).click();

  // A level that still has a role is not retired, and the page says why.
  await page.getByRole("tab", { name: "Levels" }).click();
  await page.getByRole("button", { name: `Retire the level ${level}` }).click();
  // In Plane's toast; Plane also copies it to a live region for screen readers.
  await expect(
    page
      .getByRole("region", { name: "Notifications" })
      .getByText(`1 role is still on this level ("${role}"): move them to another level first.`)
  ).toBeVisible();
  await expect(firstColumn(levels).last()).toHaveText(level);

  await page.getByRole("tab", { name: "Permissions" }).click();
  const permissions = page.getByRole("region", { name: "Permissions" });
  await permissions.getByRole("combobox", { name: `Create projects: ${role}` }).click();
  await page.getByRole("option", { name: "No", exact: true }).click();
  const cellOf = permissions
    .getByRole("row", { name: new RegExp(role) })
    .getByRole("cell")
    .nth(1);
  await expect(cellOf).toContainText("No · role");

  await page.getByRole("tab", { name: "Roles" }).click();
  await page.getByRole("button", { name: `Delete the role ${role}` }).click();
  await expect(row).toHaveCount(0);
  await page.getByRole("tab", { name: "Departments" }).click();
  await page.getByRole("button", { name: `Retire the department ${department}` }).click();
  await expect(departments.getByRole("row", { name: new RegExp(department) })).toHaveCount(0);
  await page.getByRole("tab", { name: "Levels" }).click();
  await page.getByRole("button", { name: `Retire the level ${level}` }).click();
  await expect(firstColumn(levels)).not.toContainText([level]);
});

/**
 * The chart holds a company of at least 50 roles: branches fold and unfold, it zooms, pans and fits the screen.
 * The instance admin moves a role by dragging it onto another, and from its side panel; each move is confirmed
 * first, and the chart redraws. The roles are added through the API, in a department of their own, and retired
 * after.
 */
test("Org structure, a chart of 50 roles", async ({ scenario, signedIn }) => {
  const editor = scenario.people.find((p) => mayEdit(p));
  if (!editor) throw new Error(`${scenario.company.id} has no instance admin, who alone edits the org chart.`);
  const page = await signedIn(editor.key);
  const tag = Date.now().toString(36);
  await page.goto(`/${scenario.slug}/teamos/`);
  // A department of three levels under the company's own: one head, seven leads under it, six staff under each.
  const made = await page.evaluate(
    async ({ slug, run }) => {
      const send = async (path: string, body: object) => {
        const answer = await fetch(`/api/teamos/workspaces/${slug}/structure/${path}`, {
          method: "POST",
          credentials: "include",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
        });
        if (!answer.ok) throw new Error(`${path}: ${answer.status} ${await answer.text()}`);
        return (await answer.json()) as { id: string };
      };
      const department = (await send("departments/", { name: `Big ${run}` })).id;
      const level = async (name: string) => (await send("levels/", { name })).id;
      const [top, middle, bottom] = [await level(`B1 ${run}`), await level(`B2 ${run}`), await level(`B3 ${run}`)];
      const role = async (name: string, level_id: string, reports_to_role_id: string | null) =>
        (await send("roles/", { name, department_id: department, level_id, reports_to_role_id })).id;
      const head = await role(`Head ${run}`, top, null);
      const seven = [1, 2, 3, 4, 5, 6, 7];
      const leads = await Promise.all(seven.map((i) => role(`Lead ${i} ${run}`, middle, head)));
      await Promise.all(
        seven.flatMap((i) => [1, 2, 3, 4, 5, 6].map((j) => role(`Staff ${i}.${j} ${run}`, bottom, leads[i - 1])))
      );
      return { department, levels: [top, middle, bottom] };
    },
    { slug: scenario.slug, run: tag }
  );

  const roles = await openStructure(page, scenario);
  const tree = roles.getByRole("tree", { name: "Reporting lines" });
  await expect(tree.getByRole("treeitem")).not.toHaveCount(0);
  expect(await tree.getByRole("treeitem").count()).toBeGreaterThanOrEqual(50);

  // Fit to screen: every box inside the chart's frame.
  await roles.getByRole("button", { name: "Fit to screen" }).click();
  const frame = (await tree.boundingBox())!;
  const head = box(tree, `Head ${tag}`);
  const corners = await Promise.all(
    [`Head ${tag}`, `Staff 1.1 ${tag}`, `Staff 7.6 ${tag}`].map((name) => box(tree, name).boundingBox())
  );
  for (const at of corners) {
    expect(at!.x).toBeGreaterThanOrEqual(frame.x - 1);
    expect(at!.x + at!.width).toBeLessThanOrEqual(frame.x + frame.width + 1);
  }

  // Fold a branch, then everything, and unfold again.
  await tree.getByRole("button", { name: `Collapse the branch under Lead 1 ${tag}` }).click();
  await expect(box(tree, `Staff 1.1 ${tag}`)).toHaveCount(0);
  await expect(tree.getByRole("button", { name: `Expand the branch under Lead 1 ${tag}` })).toHaveText("+ 6");
  await roles.getByRole("button", { name: "Collapse all" }).click();
  await expect(box(tree, `Lead 1 ${tag}`)).toHaveCount(0);
  await expect(head).toHaveAttribute("aria-expanded", "false");
  await roles.getByRole("button", { name: "Expand all" }).click();
  await expect(box(tree, `Staff 7.6 ${tag}`)).toBeVisible();

  // Zoom in and out, and pan by dragging the background. A chart this wide fits below the usual least zoom, 20%.
  const zoom = roles.getByRole("button", { name: /^Zoom: \d+%/ });
  expect(Number.parseInt((await zoom.textContent())!, 10)).toBeLessThan(20);
  const before = await zoom.textContent();
  await roles.getByRole("button", { name: "Zoom in" }).click();
  await expect(zoom).not.toHaveText(before!);
  await roles.getByRole("button", { name: "Zoom out" }).click();
  await expect(zoom).toHaveText(before!);
  const was = (await head.boundingBox())!;
  // From the frame's top left corner, which no box is in: its bottom may be below the window.
  const corner = (await tree.boundingBox())!;
  await page.mouse.move(corner.x + 8, corner.y + 8);
  await page.mouse.down();
  await page.mouse.move(corner.x + 128, corner.y + 68, { steps: 5 });
  await page.mouse.up();
  const now = (await head.boundingBox())!;
  expect(Math.round(now.x - was.x)).toBe(120);
  await roles.getByRole("button", { name: "Fit to screen" }).click();

  // Drag a staff role onto another lead: confirmed, then the chart redraws it there.
  await box(tree, `Staff 1.1 ${tag}`).dragTo(box(tree, `Lead 2 ${tag}`));
  const confirm = page.getByRole("dialog", { name: "Move this role?" });
  await expect(confirm).toContainText(`"Staff 1.1 ${tag}" will report to "Lead 2 ${tag}" instead of "Lead 1 ${tag}".`);
  await confirm.getByRole("button", { name: "Move" }).click();
  await expect(confirm).toHaveCount(0);
  const panel = roles.getByRole("complementary", { name: `The role Staff 1.1 ${tag}` });
  await expect(panel).toContainText(`Reports toLead 2 ${tag}`);
  await tree.getByRole("button", { name: `Collapse the branch under Lead 2 ${tag}` }).click();
  await expect(box(tree, `Staff 1.1 ${tag}`)).toHaveCount(0);
  await tree.getByRole("button", { name: `Expand the branch under Lead 2 ${tag}` }).click();

  // From the side panel: a lead, with its six roles, under no one. Cancelled first, then confirmed.
  await box(tree, `Lead 3 ${tag}`).click();
  const side = roles.getByRole("complementary", { name: `The role Lead 3 ${tag}` });
  await side.getByRole("combobox", { name: "Move under" }).click();
  await page.getByRole("option", { name: "No one (a top of the chart)" }).click();
  await side.getByRole("button", { name: "Move…" }).click();
  await expect(confirm).toContainText("The 6 roles under it move with it.");
  await confirm.getByRole("button", { name: "Cancel" }).click();
  await expect(box(tree, `Lead 3 ${tag}`)).toHaveAttribute("aria-level", "2");
  await side.getByRole("button", { name: "Move…" }).click();
  await confirm.getByRole("button", { name: "Move" }).click();
  await expect(box(tree, `Lead 3 ${tag}`)).toHaveAttribute("aria-level", "1");
  await expect(box(tree, `Staff 3.1 ${tag}`)).toHaveAttribute("aria-level", "2");

  // Retired again, bottom up, as the server allows.
  const left = await page.evaluate(
    async ({ slug, department, levels }) => {
      const base = `/api/teamos/workspaces/${slug}/structure/`;
      const all = (await (await fetch(base, { credentials: "include" })).json()) as {
        roles: { id: string; department_id: string; level_id: string }[];
      };
      const mine = all.roles.filter((r) => r.department_id === department);
      const remove = (path: string) => fetch(`${base}${path}`, { method: "DELETE", credentials: "include" });
      // Bottom up: a role is retired once no role reports to it.
      const [top, middle, bottom] = levels;
      const on = (level: string) => mine.filter((r) => r.level_id === level);
      await Promise.all(on(bottom).map((r) => remove(`roles/${r.id}/`)));
      await Promise.all(on(middle).map((r) => remove(`roles/${r.id}/`)));
      await Promise.all(on(top).map((r) => remove(`roles/${r.id}/`)));
      await remove(`departments/${department}/`);
      await Promise.all(levels.map((level) => remove(`levels/${level}/`)));
      const after = (await (await fetch(base, { credentials: "include" })).json()) as typeof all;
      return after.roles.filter((r) => r.department_id === department).length;
    },
    { slug: scenario.slug, ...made }
  );
  expect(left).toBe(0);
});
