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
      return { status: answer.status, body: (text ? JSON.parse(text) : {}) as Record<string, unknown> };
    },
    { how: method, where: path, what: body }
  );
}

/**
 * Members create and change work as Plane and their place on the org chart allow, in every workspace (ADR 0026).
 * An admin makes a project with a member in it. The member adds a work item if their role lets them create tickets,
 * changes a work item's priority, and adds a cycle and a dashboard; and Admin › Settings offers no "What members
 * change", which the server does not take either.
 */
test("Members work as the org chart allows, and no setting takes it away", async ({ scenario, signedIn }) => {
  const root = scenario.people.find((p) => p.plane_role === "admin" && p.instance_admin);
  const member = scenario.people.find((p) => p.plane_role === "member");
  if (!root || !member) throw new Error(`${scenario.company.id} needs a super user and a member.`);
  const code = `M${Date.now().toString(36).slice(-5).toUpperCase()}`;
  const admin = await signedIn(root.key);
  await admin.goto(`/${scenario.slug}/teamos/admin/?tab=settings`);
  await expect(admin.getByText("What a step of the ladder is called").first()).toBeVisible();
  await expect(admin.getByText("What members change")).toHaveCount(0);
  const settings = `/api/teamos/workspaces/${scenario.slug}/settings/`;
  expect((await call(admin, "PATCH", settings, { member_access: "status_only" })).status).toBe(400);
  const page = await signedIn(member.key);
  await page.goto(`/${scenario.slug}/teamos/`);
  let projectId = "";

  try {
    const project = await call(admin, "POST", `/api/workspaces/${scenario.slug}/projects/`, {
      name: `Work ${code}`,
      identifier: code,
      network: 0,
    });
    expect(project.status).toBe(201);
    projectId = project.body.id as string;
    const base = `/api/workspaces/${scenario.slug}/projects/${projectId}`;
    const me = await call(page, "GET", "/api/users/me/");
    const joined = await call(admin, "POST", `${base}/members/`, { members: [{ member_id: me.body.id, role: 15 }] });
    expect(joined.status).toBe(201);
    const made = await call(admin, "POST", `${base}/issues/`, { name: `Check ${code}` });
    expect(made.status).toBe(201);

    const access = await call(page, "GET", `/api/teamos/workspaces/${scenario.slug}/me/`);
    expect(access.body.reads_only).toBe(false);
    const may = access.body.permissions as Record<string, unknown>;
    const added = await call(page, "POST", `${base}/issues/`, { name: `Added ${code}` });
    expect(added.status).toBe(may.can_create_tickets ? 201 : 403);
    const priority = await call(page, "PATCH", `${base}/issues/${made.body.id as string}/`, { priority: "high" });
    expect(priority.status).toBe(204);
    const cycle = await call(page, "POST", `${base}/cycles/`, { name: `Week ${code}` });
    expect(cycle.status).toBe(201);

    await page.goto(`/${scenario.slug}/teamos/dashboards/`);
    await expect(page.getByRole("button", { name: "New dashboard" }).first()).toBeVisible();
  } finally {
    if (projectId) await call(admin, "POST", `/api/workspaces/${scenario.slug}/projects/${projectId}/archive/`);
  }
});
