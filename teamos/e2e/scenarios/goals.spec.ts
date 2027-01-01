import type { Page } from "@playwright/test";
import { expect, test } from "../fixtures";

/** A call to Plane's or our API as the signed-in person: the status and the answer. */
async function call(page: Page, method: string, path: string, body?: object) {
  return page.evaluate(
    async ({ method: how, path: where, body: what }) => {
      const init: RequestInit = { method: how, credentials: "include" };
      if (what) {
        init.headers = { "Content-Type": "application/json" };
        init.body = JSON.stringify(what);
      }
      const answer = await fetch(where, init);
      return { status: answer.status, body: (await answer.json().catch(() => ({}))) as Record<string, unknown> };
    },
    { method, path, body }
  );
}

type Named = { id: string; name: string };
type Goal = Named & { status: string; progress: { percent: number | null }; roles: { name: string }[] };

/**
 * Company goals (apps/api/plane/teamos/goals.py; apps/web/teamos/components/kpis/goals.tsx and
 * components/work-items/goal.tsx). An admin adds a goal and a project with a work item assigned to a member, links
 * the work item to the goal from its own page, and completes it: the Goals tab shows 100% and the member's role.
 * The admin marks the goal achieved. The link, the goal and the project are taken away at the end.
 */
test("Goals: a work item linked, its progress, the roles involved, and achieved", async ({ scenario, signedIn }) => {
  const root = scenario.people.find((p) => p.plane_role === "admin");
  const member = scenario.people.findLast((p) => p.plane_role === "member" && p.role);
  if (!root || !member) throw new Error(`${scenario.company.id} needs an admin and a member in the chart.`);
  const code = `G${Date.now().toString(36).slice(-5).toUpperCase()}`;
  const base = `/api/teamos/workspaces/${scenario.slug}`;
  const plane = `/api/workspaces/${scenario.slug}`;
  const admin = await signedIn(root.key);
  await admin.goto(`/${scenario.slug}/teamos/`);
  const page = await signedIn(member.key);
  await page.goto(`/${scenario.slug}/teamos/`);
  const name = `Faster claims ${code}`;
  const ids = { goal: "", project: "", issue: "" };

  try {
    const made = await call(admin, "POST", `${base}/kpis/goals/`, { name, target_date: "2030-03-31" });
    expect(made.status).toBe(201);
    ids.goal = (made.body.goals as Named[]).find((g) => g.name === name)?.id ?? "";

    const project = await call(admin, "POST", `${plane}/projects/`, {
      name: `Goals ${code}`,
      identifier: code,
      network: 2,
    });
    expect(project.status).toBe(201);
    ids.project = project.body.id as string;
    const me = (await call(page, "GET", "/api/users/me/")).body.id as string;
    const joined = await call(admin, "POST", `${plane}/projects/${ids.project}/members/`, {
      members: [{ member_id: me, role: 15 }],
    });
    expect(joined.status).toBe(201);
    const issue = await call(admin, "POST", `${plane}/projects/${ids.project}/issues/`, {
      name: `Settle sooner ${code}`,
      assignee_ids: [me],
    });
    expect(issue.status).toBe(201);
    ids.issue = issue.body.id as string;

    // The work item's own page has the goal under its properties.
    await admin.goto(`/${scenario.slug}/browse/${code}-1/`);
    await admin.getByRole("combobox", { name: "Goal" }).click();
    await admin.getByRole("option", { name }).click();
    await expect
      .poll(async () => {
        const link = await call(admin, "GET", `${base}/projects/${ids.project}/work-items/${ids.issue}/goal/`);
        return (link.body.goal as Named | null)?.name;
      })
      .toBe(name);

    // Completed: the goal is at 100%, and the member's role is involved.
    const states = (await call(admin, "GET", `${plane}/projects/${ids.project}/states/`)).body as unknown;
    const done = (states as { id: string; group: string }[]).find((s) => s.group === "completed");
    if (!done) throw new Error("The new project has no completed state.");
    const moved = await call(admin, "PATCH", `${plane}/projects/${ids.project}/issues/${ids.issue}/`, {
      state_id: done.id,
    });
    expect(moved.status).toBeLessThan(300);
    const mine = ((await call(admin, "GET", `${base}/goals/`)).body.goals as Goal[]).find((g) => g.id === ids.goal);
    expect(mine?.progress.percent).toBe(100);
    expect(mine?.roles.map((r) => r.name)).toContain(member.role);

    await admin.goto(`/${scenario.slug}/teamos/kpis/?part=goals`);
    const row = admin.getByRole("article", { name });
    const toggle = row.getByRole("button", { name, exact: true });
    if ((await toggle.getAttribute("aria-expanded")) === "false") await toggle.click();
    await expect(row.getByText("1 of 1 · 100%")).toBeVisible();
    await expect(row.getByText(`${member.role} · 1`)).toBeVisible();

    // The admin says it was achieved; the member reads it and has nothing to change.
    await row.getByRole("button", { name: `Actions for the company goal ${name}` }).click();
    await admin.getByRole("menuitem", { name: "Work items and roles" }).click();
    await admin.getByRole("button", { name: "Mark achieved or missed" }).click();
    await admin.getByRole("textbox", { name: "Note" }).fill("Ahead of the date");
    await admin.getByRole("button", { name: "Save" }).click();
    await expect(admin.getByText("Marked achieved")).toBeVisible();

    await page.goto(`/${scenario.slug}/teamos/kpis/?part=goals&goal=${ids.goal}`);
    await expect(page.getByText("Ahead of the date")).toBeVisible();
    await expect(page.getByRole("button", { name: "Mark achieved or missed" })).toHaveCount(0);
  } finally {
    if (ids.issue) {
      await call(admin, "PUT", `${base}/projects/${ids.project}/work-items/${ids.issue}/goal/`, { goal_id: null });
    }
    if (ids.goal) await call(admin, "DELETE", `${base}/kpis/goals/${ids.goal}/`);
    if (ids.project) await call(admin, "POST", `${plane}/projects/${ids.project}/archive/`);
  }
});
