import type { Page } from "@playwright/test";
import { expect, openCompanyPage, test } from "../fixtures";

/** A call to our API as the signed-in person: the status and the answer. */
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
type Person = { id: string; role_id: string; is_me: boolean };

/**
 * Goals in three levels (apps/api/plane/teamos/kpis.py; apps/web/teamos/app/kpis/page.tsx). An admin adds a company
 * goal, a department goal and two individual goals of a member's role: weights of 90 are refused,
 * 100 saved. On the Performance tab the admin marks the member for this quarter (Exceeded and Met) and sees the total
 * and its mark; the member reads their own, has nothing to choose and no Role forms tab. The second goal is then marked from the
 * work items of a project: the tree says how, and its mark is no longer given by hand. The marks, the form and the
 * goals are taken away at the end.
 */
test("KPIs: three levels of goals, a role's form, a quarter's marks, and who reads them", async ({
  scenario,
  signedIn,
}) => {
  const root = scenario.people.find((p) => p.plane_role === "admin");
  const member = scenario.people.findLast((p) => p.plane_role === "member" && p.role);
  if (!root || !member) throw new Error(`${scenario.company.id} needs an admin and a member in the chart.`);
  const code = Date.now().toString(36).slice(-5).toUpperCase();
  const base = `/api/teamos/workspaces/${scenario.slug}/kpis`;
  const admin = await signedIn(root.key);
  await admin.goto(`/${scenario.slug}/teamos/`);
  const page = await signedIn(member.key);
  await page.goto(`/${scenario.slug}/teamos/`);

  const mine = (await call(page, "GET", `${base}/`)).body;
  const me = (mine.people as Person[]).find((p) => p.is_me);
  if (!me) throw new Error(`${member.key} is not in the org chart.`);
  expect(mine.can_edit).toBe(false);
  const quarter = mine.quarter as { year: number; quarter: number; label: string };
  const ids = { goal: "", group: "", kpis: [] as string[] };
  const found = (body: Record<string, unknown>, list: string, name: string) =>
    (body[list] as Named[]).find((row) => row.name === name)?.id ?? "";

  try {
    // A member who manages nobody may not add to the library, and is told why.
    const refused = await call(page, "POST", `${base}/goals/`, { name: `Goal ${code}` });
    if (!mine.is_manager) expect(refused.status).toBe(403);

    const goal = await call(admin, "POST", `${base}/goals/`, { name: `Growth ${code}` });
    expect(goal.status).toBe(201);
    ids.goal = found(goal.body, "goals", `Growth ${code}`);
    const group = await call(admin, "POST", `${base}/groups/`, { name: `Delivery ${code}`, goal_id: ids.goal });
    ids.group = found(group.body, "groups", `Delivery ${code}`);
    const first = await call(admin, "POST", `${base}/items/`, {
      name: `On time ${code}`,
      role_id: me.role_id,
      group_id: ids.group,
      target: "90%",
    });
    expect(first.status).toBe(201);
    const second = await call(admin, "POST", `${base}/items/`, {
      name: `Quality ${code}`,
      role_id: me.role_id,
      group_id: ids.group,
      target: "90%",
    });
    expect(second.status).toBe(201);
    ids.kpis = [found(second.body, "kpis", `On time ${code}`), found(second.body, "kpis", `Quality ${code}`)];

    // The weights of a form total 100.
    const short = await call(admin, "PUT", `${base}/roles/${me.role_id}/`, {
      kpis: [
        { kpi_id: ids.kpis[0], weight: 60 },
        { kpi_id: ids.kpis[1], weight: 30 },
      ],
    });
    expect(short.status).toBe(400);
    expect(short.body.code).toBe("weights");
    const whole = await call(admin, "PUT", `${base}/roles/${me.role_id}/`, {
      kpis: [
        { kpi_id: ids.kpis[0], weight: 60 },
        { kpi_id: ids.kpis[1], weight: 40 },
      ],
    });
    expect(whole.status).toBe(200);

    // The company goal opens to its goals for roles, each with a dot for every person who has it: a ring, and the
    // person's name, while they have no mark.
    await admin.goto(`/${scenario.slug}/teamos/kpis/?part=goals`);
    const card = admin.getByRole("article", { name: `Growth ${code}` });
    const toggle = card.getByRole("button", { name: `Growth ${code}`, exact: true });
    if ((await toggle.getAttribute("aria-expanded")) === "false") await toggle.click();
    const goalRow = card.getByRole("listitem").filter({ hasText: `On time ${code}` });
    await expect(goalRow.getByRole("link", { name: /· No mark yet$/ })).toBeVisible();
    await expect(card.getByText("No marks yet")).toBeVisible();

    // The admin marks the member: exceeded (2) at 60 and met (1) at 40 weigh 1.6, which is exceeded.
    await admin.goto(`/${scenario.slug}/teamos/kpis/?part=results&person=${me.id}`);
    await admin.getByRole("combobox", { name: `Mark of On time ${code}` }).click();
    await admin.getByRole("option", { name: "Exceeded" }).click();
    await admin.getByRole("combobox", { name: `Mark of Quality ${code}` }).click();
    await admin.getByRole("option", { name: "Met", exact: true }).click();
    await admin.getByRole("textbox", { name: `Note on On time ${code}` }).fill("Ahead every week");
    await admin.getByRole("button", { name: "Save the marks" }).click();
    await expect
      .poll(async () => {
        const saved = await call(admin, "GET", `${base}/people/${me.id}/scores/`);
        return [saved.body.total, saved.body.mark];
      })
      .toEqual([1.6, "exceeded"]);

    // The member reads them, from the top bar's menu, and has nothing to type in.
    await page.goto(`/${scenario.slug}/teamos/`);
    await openCompanyPage(page, "KPIs");
    await expect(page.getByRole("tab", { name: "Role forms" })).toHaveCount(0);
    await page.getByRole("tab", { name: "Performance" }).click();
    await expect(page.getByText("Exceeded").first()).toBeVisible();
    await expect(page.getByText("Ahead every week")).toBeVisible();
    await expect(page.getByText("Your line manager marks your goals.")).toBeVisible();
    await expect(page.getByRole("combobox", { name: /^Mark of/ })).toHaveCount(0);
    await expect(page.getByRole("button", { name: "Save the marks" })).toHaveCount(0);
    const own = await call(page, "PUT", `${base}/people/${me.id}/scores/`, {
      year: quarter.year,
      quarter: quarter.quarter,
      scores: [{ kpi_id: ids.kpis[0], mark: "exceeded", note: "" }],
    });
    expect(own.status).toBe(403);

    // Marked from work items: the number of a project's work items assigned to the person, met at one.
    const offered = (await call(admin, "GET", `${base}/measure-fields/`)).body.projects as Named[];
    if (offered.length) {
      const measured = await call(admin, "PATCH", `${base}/items/${ids.kpis[1]}/`, {
        project_id: offered[0].id,
        measure: { figure: "count", met: 1 },
      });
      expect(measured.status).toBe(200);
      const byHand = await call(admin, "PUT", `${base}/people/${me.id}/scores/`, {
        year: quarter.year,
        quarter: quarter.quarter,
        scores: [{ kpi_id: ids.kpis[1], mark: "met", note: "" }],
      });
      expect(byHand.status).toBe(400);
      expect(String(byHand.body.error)).toContain("is marked from work items");
      await admin.goto(`/${scenario.slug}/teamos/kpis/?part=results&person=${me.id}`);
      const row = admin.getByRole("row", { name: new RegExp(`Quality ${code}`) });
      await expect(row.getByRole("button", { name: `See the work items behind Quality ${code}` })).toBeVisible();
      await expect(admin.getByRole("combobox", { name: `Mark of Quality ${code}` })).toHaveCount(0);
    }
  } finally {
    if (ids.kpis.length) {
      await call(admin, "PUT", `${base}/people/${me.id}/scores/`, {
        year: quarter.year,
        quarter: quarter.quarter,
        scores: [{ kpi_id: ids.kpis[0], mark: null, note: "" }],
      });
      await call(admin, "PUT", `${base}/roles/${me.role_id}/`, { kpis: [] });
      await Promise.all(ids.kpis.map((id) => call(admin, "DELETE", `${base}/items/${id}/`)));
    }
    if (ids.group) await call(admin, "DELETE", `${base}/groups/${ids.group}/`);
    if (ids.goal) await call(admin, "DELETE", `${base}/goals/${ids.goal}/`);
  }
});
