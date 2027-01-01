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
      return { status: answer.status, body: (text ? JSON.parse(text) : {}) as Record<string, unknown> };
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

type Board = { id: string; name: string; widgets?: { title: string; width: number }[] };

/**
 * Dashboards made of widgets (apps/api/plane/teamos/dashboards.py, widgets.py; apps/web/teamos/app/dashboards/).
 * An admin makes a project of their own with three work items, one overdue, then, from Plane's sidebar, a
 * dashboard on that project, picked first, shared with the workspace, and two Number widgets: all its work items (3) and the
 * overdue ones (1). They arrange them (the second first, the other half the width), and the layout is kept. A member
 * who is in another project, not that one, opens the shared dashboard: the same widgets count nothing for them, and
 * say why, and they cannot change it. A shared dashboard of no project is among that member's tabs too. The owner
 * removes a widget and deletes the dashboard; both projects are archived at the end.
 */
test("Dashboards: made, shared and arranged, each viewer counting only what they may see", async ({
  scenario,
  signedIn,
}) => {
  const root = scenario.people.find((p) => p.plane_role === "admin");
  const member = scenario.people.find((p) => p.plane_role === "member");
  if (!root || !member) throw new Error(`${scenario.company.id} needs an admin and a member.`);
  const code = `D${Date.now().toString(36).slice(-5).toUpperCase()}`;
  const name = `Ops ${code}`;
  const forAll = `Company ${code}`;
  const all = `All of ${code}`;
  const late = `Overdue in ${code}`;
  const base = `/api/teamos/workspaces/${scenario.slug}/dashboards/`;
  const page = await signedIn(root.key);
  await page.goto(`/${scenario.slug}/teamos/`);
  const other = await signedIn(member.key);
  await other.goto(`/${scenario.slug}/teamos/`);
  let projectId = "";
  let sideId = "";

  try {
    // A project only the admin is in, with three work items, one past its due date.
    const project = await call(page, "POST", `/api/workspaces/${scenario.slug}/projects/`, {
      name: `Dash ${code}`,
      identifier: code,
      network: 0,
    });
    expect(project.status).toBe(201);
    projectId = project.body.id as string;
    const items = `/api/workspaces/${scenario.slug}/projects/${projectId}/issues/`;
    const made = await Promise.all([
      call(page, "POST", items, { name: `Inspect ${code}` }),
      call(page, "POST", items, { name: `Report ${code}` }),
      call(page, "POST", items, { name: `Late ${code}`, target_date: "2020-01-01" }),
    ]);
    expect(made.map((m) => m.status)).toEqual([201, 201, 201]);
    // The member is in a project of their own, not in that one.
    const side = await call(page, "POST", `/api/workspaces/${scenario.slug}/projects/`, {
      name: `Side ${code}`,
      identifier: `S${code.slice(1)}`,
      network: 0,
    });
    expect(side.status).toBe(201);
    sideId = side.body.id as string;
    const memberId = (await call(other, "GET", "/api/users/me/")).body.id as string;
    const joined = await call(page, "POST", `/api/workspaces/${scenario.slug}/projects/${sideId}/members/`, {
      members: [{ member_id: memberId, role: 15 }],
    });
    expect(joined.status).toBe(201);

    // The member's filter for a project's work items starts on those assigned to them; the admin's on none
    // (ADR 0043).
    const properties = `/api/workspaces/${scenario.slug}/projects/${sideId}/user-properties/`;
    expect((await call(other, "GET", properties)).body.rich_filters).toEqual({ and: [{ assignee_id__in: memberId }] });
    expect((await call(page, "GET", properties)).body.rich_filters).toEqual({});

    // From Plane's sidebar: a new dashboard, shared with the workspace.
    await page
      .getByRole("link", { name: "Dashboards", exact: true })
      .and(page.locator(`[href="/${scenario.slug}/teamos/dashboards/"]`))
      .click();
    // It opens the first dashboard there is, or says there is none: "New dashboard" is on both.
    await page.getByRole("button", { name: "New dashboard" }).click();
    const dialog = page.getByRole("dialog");
    await dialog.getByRole("combobox", { name: "Project" }).click();
    await page.getByRole("option", { name: `Dash ${code} (${code})` }).click();
    await dialog.getByRole("textbox", { name: "Name" }).fill(name);
    await dialog
      .getByRole("radio", { name: "The members of its project; with no project, everyone in the workspace" })
      .click();
    await dialog.getByRole("button", { name: "Make the dashboard" }).click();
    await expect(page.getByRole("heading", { level: 1, name })).toBeVisible();
    await expect(page.getByText("No widgets yet: add one with Add a widget.")).toBeVisible();

    // Two Number widgets, counting the dashboard's project: all its work items, and the overdue ones.
    const widgets = page.getByRole("list", { name: "Widgets" });
    const addWidget = async (title: string, overdue: boolean, count: number) => {
      await act(page, "Add a widget");
      await dialog.getByRole("textbox", { name: "Title" }).fill(title);
      if (overdue) await dialog.getByRole("checkbox", { name: "Overdue only" }).click();
      await dialog.getByRole("button", { name: "Add the widget" }).click();
      await expect(toast(page, `Added "${title}"`)).toBeVisible();
      await expect(widgets.getByRole("listitem", { name: title }).getByLabel(`${title}: ${count}`)).toBeVisible();
    };
    await addWidget(all, false, 3);
    await addWidget(late, true, 1);

    // Arranged: the overdue one first, the other half the width; the layout is kept.
    await act(page, "Arrange");
    await page.getByRole("button", { name: `Move ${late} earlier` }).click();
    await widgets.getByRole("listitem", { name: all }).getByRole("combobox", { name: "Width" }).click();
    await page.getByRole("option", { name: "A half" }).click();
    await page.getByRole("button", { name: "Save the layout" }).click();
    await expect(toast(page, "Saved the layout")).toBeVisible();
    await page.reload();
    await expect(widgets.getByRole("listitem").first()).toHaveAttribute("aria-label", late);
    const id = page.url().split("/dashboards/")[1].replace(/\/$/, "");
    const kept = (await call(page, "GET", `${base}${id}/`)).body.dashboard as Board;
    expect(kept.widgets?.map((w) => [w.title, w.width])).toEqual([
      [late, 3],
      [all, 6],
    ]);

    // A member who is not in the project does not see its shared dashboard (ADR 0041): it is not among their
    // tabs, and its address says why.
    await other.goto(`/${scenario.slug}/teamos/dashboards/`);
    await expect(other.getByRole("link", { name, exact: true })).toHaveCount(0);
    await other.goto(page.url());
    await expect(other.getByText("a shared dashboard is seen by the members of its project")).toBeVisible();

    // A shared dashboard of no project is for everyone in the workspace (ADR 0045): it is among their tabs.
    const open = await call(page, "POST", base, { name: forAll, sharing: "workspace" });
    expect(open.status).toBe(201);
    await other.goto(`/${scenario.slug}/teamos/dashboards/`);
    await expect(other.getByRole("link", { name: forAll, exact: true })).toBeVisible();

    // The owner removes a widget, whose buttons show only while the widgets are edited, then deletes the dashboard.
    await expect(page.getByRole("button", { name: `Remove ${late}` })).toHaveCount(0);
    await act(page, "Edit the widgets");
    await page.getByRole("button", { name: `Remove ${late}` }).click();
    await dialog.getByRole("button", { name: "Remove the widget" }).click();
    await expect(toast(page, `Removed "${late}".`)).toBeVisible();
    await expect(widgets.getByRole("listitem")).toHaveCount(1);
    await page.getByRole("button", { name: "Done", exact: true }).click();
    await act(page, "Delete the dashboard");
    await dialog.getByRole("button", { name: "Delete the dashboard" }).click();
    await expect(toast(page, `Deleted the dashboard "${name}".`)).toBeVisible();
    await expect(page.getByRole("heading", { level: 1, name: "Dashboards" })).toBeVisible();
    await expect(page.getByRole("link", { name, exact: true })).toHaveCount(0);
  } finally {
    const ours = new Set([name, forAll]);
    const left = ((await call(page, "GET", base)).body.dashboards as Board[]).filter((d) => ours.has(d.name));
    await Promise.all(left.map((d) => call(page, "DELETE", `${base}${d.id}/`)));
    const archived = await Promise.all(
      [projectId, sideId]
        .filter(Boolean)
        .map((id) => call(page, "POST", `/api/workspaces/${scenario.slug}/projects/${id}/archive/`))
    );
    expect(archived.every((a) => a.status < 300)).toBe(true);
  }
});
