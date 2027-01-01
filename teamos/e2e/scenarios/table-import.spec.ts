/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import type { Page } from "@playwright/test";
import { expect, test } from "../fixtures";

type Answer = { status: number; body: unknown };

/** A call to Plane's or our API as the signed-in person: the status and the answer. */
async function call(page: Page, method: string, path: string, body?: object): Promise<Answer> {
  return page.evaluate(
    async ({ how, where, what }) => {
      const init: RequestInit = { method: how, credentials: "include" };
      if (what) {
        init.headers = { "Content-Type": "application/json" };
        init.body = JSON.stringify(what);
      }
      const answer = await fetch(where, init);
      return { status: answer.status, body: (await answer.json().catch(() => null)) as unknown };
    },
    { how: method, where: path, what: body }
  );
}

const csv = (lines: string[]) => ({
  name: "Visit log.csv",
  mimeType: "text/csv",
  buffer: Buffer.from(lines.join("\r\n")),
});

/**
 * "Import a table" on a project's Hooks page (apps/web/teamos/components/hooks/table.tsx): an admin of the project
 * chooses a CSV file, sees where each of its columns would go and which states the project lacks, and imports it:
 * the states, the fields, a template and the table's hook are made, then a work item of each row, and the row
 * nobody named is left out with the reason. The same table again, through "Import a file" on the hook's page,
 * updates its rows and makes none twice; a file of another table is refused with the reason, and so is a member
 * of the project.
 */
test("An admin imports a table from a CSV file on a project's Hooks page", async ({ scenario, signedIn }) => {
  const root = scenario.people.find((p) => p.plane_role === "admin");
  const member = scenario.people.findLast((p) => p.plane_role === "member");
  if (!root || !member) throw new Error(`${scenario.company.id} needs an admin and a member.`);
  const code = `V${Date.now().toString(36).slice(-5).toUpperCase()}`;
  const admin = await signedIn(root.key);
  await admin.goto(`/${scenario.slug}/teamos/`);
  const made = await call(admin, "POST", `/api/workspaces/${scenario.slug}/projects/`, {
    name: `Visits ${code}`,
    identifier: code,
    network: 2,
  });
  expect(made.status).toBe(201);
  const projectId = (made.body as { id: string }).id;
  const them = await signedIn(member.key);
  await them.goto(`/${scenario.slug}/teamos/`);
  const joined = await call(admin, "POST", `/api/workspaces/${scenario.slug}/projects/${projectId}/members/`, {
    members: [{ member_id: ((await call(them, "GET", "/api/users/me/")).body as { id: string }).id, role: 15 }],
  });
  expect(joined.status).toBe(201);
  const settings = `/${scenario.slug}/settings/projects/${projectId}`;
  const ours = `/api/teamos/workspaces/${scenario.slug}/projects/${projectId}`;
  // The fields are the workspace's: named for this run, so that another run's are not found in their place.
  const visits = [
    `Workshop Name,Location ${code},Visit Date,Outcome ${code},Status`,
    "Quay Motors,Port,Dec 23,Assessed,Planned",
    "Harbour Garage,Old town,Dec 9,Assessment done,Completed",
    ",Old town,Dec 9,,Planned",
  ];
  const year = new Date().getFullYear();

  // The file is read first: where each column would go, its dates as they are read, and the states it names.
  await admin.goto(`${settings}/hooks/`);
  await expect(admin.getByRole("heading", { name: "Hooks", exact: true })).toBeVisible();
  await admin.getByLabel("A CSV file to import as a table").setInputFiles(csv(visits));
  const form = admin.getByRole("dialog", { name: 'Import "Visit log.csv"' });
  await expect(form.getByText(`Each of its 3 rows becomes a work item of the Visits ${code} project.`)).toBeVisible();
  await expect(form.getByRole("textbox", { name: "The hook's name" })).toHaveValue("Visit log");
  await expect(form.getByRole("textbox", { name: "The template's name" })).toHaveValue("Visit log");
  await expect(form.getByText(`In 3 of 3 rows. Read as: ${year}-12-23, ${year}-12-09.`)).toBeVisible();
  await expect(form.getByText('New state "Planned"')).toBeVisible();
  await expect(form.getByText('New state "Completed"')).toBeVisible();
  await expect(form.getByRole("textbox", { name: "The new field's label" })).toHaveCount(2);
  const before = (await call(admin, "GET", `${ours}/hooks/`)).body as { hooks: unknown[] };
  expect(before.hooks).toHaveLength(0);
  await form.getByRole("button", { name: "Import 3 rows" }).click();

  // What became of the rows, the one left out with its number in the file and the reason.
  const done = admin.getByRole("dialog", { name: 'Imported "Visit log.csv"' });
  await expect(done.getByText("2 work items made, 0 updated, 1 row left out.")).toBeVisible();
  await expect(
    done.getByText(
      'Row 4: The work item has no name: the mapping\'s name, "{Workshop Name}", found nothing in this delivery.'
    )
  ).toBeVisible();
  await done.getByRole("button", { name: "Close" }).first().click();

  // What it made: the states, a template with the fields, and the hook, which keeps where each column goes.
  const states = (await call(admin, "GET", `/api/workspaces/${scenario.slug}/projects/${projectId}/states/`)).body as {
    name: string;
    group: string;
  }[];
  expect(states.find((s) => s.name === "Planned")?.group).toBe("unstarted");
  expect(states.find((s) => s.name === "Completed")?.group).toBe("completed");
  const templates = (await call(admin, "GET", `${ours}/templates/`)).body as {
    templates: { name: string; fields: { label: string }[] }[];
  };
  expect(templates.templates.map((t) => t.name)).toEqual(["Visit log"]);
  expect(templates.templates[0].fields.map((f) => f.label).toSorted()).toEqual([`Location ${code}`, `Outcome ${code}`]);
  const row = admin.getByRole("row").filter({ hasText: "Visit log" });
  await expect(row.getByText("Refused").or(row.getByText("Created"))).toBeVisible();
  await row.getByRole("link", { name: "Visit log" }).click();
  await expect(admin.getByRole("heading", { name: "Visit log" })).toBeVisible();
  const log = admin.getByRole("region", { name: "Recent submissions" });
  await expect(log.getByText("2 created, 1 refused.")).toBeVisible();

  // The same table again, with one cell changed: its rows are found by their name and updated, none made twice.
  const later = visits.with(1, "Quay Motors,Port,Dec 24,Assessed again,Planned");
  await admin.getByLabel("A CSV file to import through the hook Visit log").setInputFiles(csv(later));
  const again = admin.getByRole("dialog", { name: 'Imported "Visit log.csv"' });
  await expect(again.getByText("0 work items made, 2 updated, 1 row left out.")).toBeVisible();
  await again.getByRole("button", { name: "Close" }).first().click();
  await expect(log.getByText("2 created, 2 updated, 2 refused.")).toBeVisible();

  // A file of another table is not taken for this one.
  await admin.getByLabel("A CSV file to import through the hook Visit log").setInputFiles({
    name: "Garages.csv",
    mimeType: "text/csv",
    buffer: Buffer.from("Garage,Town\r\nQuay Motors,Port"),
  });
  const wrong = admin.getByRole("dialog", { name: '"Garages.csv" was not imported' });
  await expect(wrong.getByRole("alert")).toContainText(
    '"Garages.csv" has no column "Workshop Name", where the hook "Visit log" reads each row\'s name.'
  );
  await wrong.getByRole("button", { name: "Close" }).first().click();

  // A member of the project reads no file into it.
  const refused = await call(them, "POST", `${ours}/hooks/csv/`, { name: "Visit log.csv", content: "" });
  expect(refused.status).toBe(403);
  expect((refused.body as { error: string }).error).toBe(
    `Only an admin of the Visits ${code} project, or of the workspace, sees and changes its hooks.`
  );
});
