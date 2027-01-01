/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import type { Page } from "@playwright/test";
import { expect, test } from "../fixtures";

/** A call to Plane's or our API as the signed-in person: the status and the answer. */
async function call(page: Page, method: string, path: string, body?: object) {
  return page.evaluate(
    async ({ how, where, what }) => {
      const init: RequestInit = { method: how, credentials: "include" };
      if (what) {
        init.headers = { "Content-Type": "application/json" };
        init.body = JSON.stringify(what);
      }
      const answer = await fetch(where, init);
      const text = await answer.text();
      return { status: answer.status, body: (text ? JSON.parse(text) : {}) as unknown };
    },
    { how: method, where: path, what: body }
  );
}

const toast = (page: Page, text: string) => page.getByRole("region", { name: "Notifications" }).getByText(text).first();

/** Opens the dashboard's "more" menu and picks one of its actions. */
const act = async (page: Page, action: string) => {
  await page.getByRole("button", { name: "Actions for the dashboard" }).click();
  await page.getByRole("menuitem", { name: action }).click();
};

type Listed = { dashboards: { id: string; name: string }[] };
type Template = { fields: { key: string; label: string }[] };

/**
 * The company's own fields in a dashboard's widgets (apps/api/plane/teamos/widget_fields.py, ADR 0046;
 * apps/web/teamos/components/dashboards/conditions.tsx). An admin makes a project whose default template asks for
 * a choice field, "Visit result", and three work items: two Agreed and one with no value. On a dashboard of that
 * project they add, from the editor, sideways bars by that field (Agreed 2, No value 1) and a Number of the work
 * items where the field has no value (1). A click on the Agreed bar lists its two work items. Then a checklist of
 * the field (ADR 0047; parts.tsx, checklist.tsx): Agreed 2, Declined 0, No value 1, and the two behind the first.
 * The dashboard is deleted and the project archived at the end.
 */
test("Dashboard widgets: counted by a field, and only where it has a value", async ({ scenario, signedIn }) => {
  const root = scenario.people.find((p) => p.plane_role === "admin");
  if (!root) throw new Error(`${scenario.company.id} needs an admin.`);
  const code = `V${Date.now().toString(36).slice(-5).toUpperCase()}`;
  const name = `Results ${code}`;
  const project = `Visits ${code}`;
  const base = `/api/teamos/workspaces/${scenario.slug}/dashboards/`;
  const page = await signedIn(root.key);
  await page.goto(`/${scenario.slug}/teamos/`);
  let projectId = "";

  try {
    const made = await call(page, "POST", `/api/workspaces/${scenario.slug}/projects/`, {
      name: project,
      identifier: code,
      network: 0,
    });
    expect(made.status).toBe(201);
    projectId = (made.body as { id: string }).id;
    const template = await call(
      page,
      "POST",
      `/api/teamos/workspaces/${scenario.slug}/projects/${projectId}/templates/`,
      {
        name: "Visit",
        is_default: true,
        fields: [{ label: "Visit result", type: "choice", options: ["Agreed", "Declined"] }],
      }
    );
    expect(template.status).toBe(201);
    const key = (template.body as Template).fields.find((f) => f.label === "Visit result")?.key;
    if (!key) throw new Error("The template's answer has no Visit result field.");
    const plane = `/api/workspaces/${scenario.slug}/projects/${projectId}`;
    const items = await Promise.all([
      call(page, "POST", `${plane}/issues/`, { name: `First ${code}`, teamos: { values: { [key]: "Agreed" } } }),
      call(page, "POST", `${plane}/issues/`, { name: `Second ${code}`, teamos: { values: { [key]: "Agreed" } } }),
      call(page, "POST", `${plane}/issues/`, { name: `Third ${code}` }),
    ]);
    expect(items.map((i) => i.status)).toEqual([201, 201, 201]);

    await page.goto(`/${scenario.slug}/teamos/dashboards/`);
    await page.getByRole("button", { name: "New dashboard" }).click();
    const dialog = page.getByRole("dialog");
    await dialog.getByRole("combobox", { name: "Project" }).click();
    await page.getByRole("option", { name: `${project} (${code})` }).click();
    await dialog.getByRole("textbox", { name: "Name" }).fill(name);
    await dialog.getByRole("button", { name: "Make the dashboard" }).click();
    await expect(page.getByRole("heading", { level: 1, name })).toBeVisible();
    const widgets = page.getByRole("list", { name: "Widgets" });

    // Bars drawn sideways, a bar for each value of the field, then one for the work items with none.
    await act(page, "Add a widget");
    await dialog.getByRole("combobox", { name: "Kind" }).click();
    await page.getByRole("option", { name: "Horizontal bar chart" }).click();
    await dialog.getByRole("textbox", { name: "Title" }).fill(`By result ${code}`);
    await dialog.getByRole("combobox", { name: "Show" }).click();
    await page.getByRole("option", { name: "Work items by Visit result" }).click();
    await dialog.getByRole("button", { name: "Add the widget" }).click();
    await expect(toast(page, `Added "By result ${code}"`)).toBeVisible();
    const bars = widgets.getByRole("listitem", { name: `By result ${code}` }).getByRole("list");
    await expect(bars.getByRole("button")).toHaveText(["Agreed2", "No value1"]);

    // A click on a bar lists the work items behind it.
    await bars.getByRole("button", { name: "Agreed" }).click();
    const behind = page.getByRole("dialog");
    await expect(behind.getByRole("link", { name: `First ${code}` })).toBeVisible();
    await expect(behind.getByRole("link", { name: `Second ${code}` })).toBeVisible();
    await expect(behind.getByRole("link", { name: `Third ${code}` })).toBeHidden();
    await behind.getByRole("button", { name: "Close" }).click();

    // A Number of the work items where the field has no value.
    await act(page, "Add a widget");
    await dialog.getByRole("textbox", { name: "Title" }).fill(`No result ${code}`);
    await dialog.getByRole("button", { name: "Add a condition" }).click();
    await dialog.getByRole("combobox", { name: "Condition 1: the field" }).click();
    await page.getByRole("option", { name: "Visit result" }).click();
    await dialog.getByRole("combobox", { name: "Condition 1: how it is asked" }).click();
    await page.getByRole("option", { name: "has no value" }).click();
    await expect(dialog.getByRole("textbox", { name: "Condition 1: the value" })).toBeHidden();
    await dialog.getByRole("button", { name: "Add the widget" }).click();
    await expect(toast(page, `Added "No result ${code}"`)).toBeVisible();
    const number = widgets.getByRole("listitem", { name: `No result ${code}` });
    await expect(number.getByLabel(`No result ${code}: 1`)).toBeVisible();
    await expect(number.getByText("Visit result has no value")).toBeVisible();

    // A checklist of the field: a column for each of its options and one for no value, each number a list behind it.
    await act(page, "Add a widget");
    await dialog.getByRole("combobox", { name: "Kind" }).click();
    await page.getByRole("option", { name: "Checklist" }).click();
    await dialog.getByRole("textbox", { name: "Title" }).fill(`Results ${code}`);
    await dialog.getByRole("button", { name: "Add a row" }).click();
    await dialog.getByRole("combobox", { name: "Row 1: the field" }).click();
    await page.getByRole("option", { name: "Visit result" }).click();
    await dialog.getByRole("button", { name: "Add the widget" }).click();
    await expect(toast(page, `Added "Results ${code}"`)).toBeVisible();
    const row = widgets
      .getByRole("listitem", { name: `Results ${code}` })
      .getByRole("row")
      .filter({ has: page.getByRole("rowheader", { name: "Visit result" }) });
    await expect(row.getByRole("cell")).toHaveText(["2", "0", "1"]);
    await row.getByRole("button").first().click();
    await expect(behind.getByRole("link", { name: `First ${code}` })).toBeVisible();
    await expect(behind.getByRole("link", { name: `Third ${code}` })).toBeHidden();
    await behind.getByRole("button", { name: "Close" }).click();
  } finally {
    const listed = (await call(page, "GET", base)).body as Listed;
    const left = listed.dashboards.filter((d) => d.name === name);
    await Promise.all(left.map((d) => call(page, "DELETE", `${base}${d.id}/`)));
    if (projectId)
      expect(
        (await call(page, "POST", `/api/workspaces/${scenario.slug}/projects/${projectId}/archive/`)).status
      ).toBeLessThan(300);
  }
});
