/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { readFileSync } from "node:fs";
import { expect, test } from "../fixtures";

type Project = { status: number; id: string; name: string };
type StatesFile = { teamos_setup: number; states: { project: string; name: string; group: string; color: string }[] };

/**
 * "Export" and "Import" on Plane's States page of a project: an admin of the project saves its states as a file
 * and adds them to another project, which gets the states it lacks and keeps its own; a second import adds
 * nothing; a member of the workspace who is not an admin of the project is refused with the reason. The projects
 * and the extra state are made through Plane's own API, as its forms do.
 */
test("An admin exports a project's states and imports them into another project", async ({ scenario, signedIn }) => {
  const root = scenario.people.find((p) => p.plane_role === "admin");
  const other = scenario.people.find((p) => p.plane_role === "member");
  if (!root || !other) throw new Error(`${scenario.company.id} needs an admin and a member.`);
  const admin = await signedIn(root.key);
  await admin.goto(`/${scenario.slug}/teamos/`);
  const code = Date.now().toString(36).slice(-4).toUpperCase();
  const make = (name: string, identifier: string) =>
    admin.evaluate(
      async ({ slug, body }) => {
        const answer = await fetch(`/api/workspaces/${slug}/projects/`, {
          method: "POST",
          credentials: "include",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
        });
        return { status: answer.status, ...((await answer.json()) as { id: string; name: string }) };
      },
      { slug: scenario.slug, body: { name, identifier, network: 2 } }
    ) as Promise<Project>;
  const from = await make(`Claims ${code}`, `SA${code}`);
  const into = await make(`Depot ${code}`, `SB${code}`);
  expect([from.status, into.status]).toEqual([201, 201]);
  const added = await admin.evaluate(
    async ({ slug, id }) => {
      const answer = await fetch(`/api/workspaces/${slug}/projects/${id}/states/`, {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name: "On hold", group: "unstarted", color: "#E5852A" }),
      });
      return answer.status;
    },
    { slug: scenario.slug, id: from.id }
  );
  expect(added).toBe(200);

  // Export: the project's states as a file named after it.
  await admin.goto(`/${scenario.slug}/settings/projects/${from.id}/states/`);
  await expect(admin.getByRole("heading", { name: "States", exact: true })).toBeVisible();
  const download = admin.waitForEvent("download");
  await admin.getByRole("button", { name: "Export the states" }).click();
  const saved = await download;
  expect(saved.suggestedFilename()).toBe(`SA${code}-states.json`);
  const path = await saved.path();
  const file = JSON.parse(readFileSync(path, "utf8")) as StatesFile;
  expect(file.teamos_setup).toBe(1);
  expect(file.states.every((s) => s.project === `SA${code}`)).toBe(true);
  expect(file.states.map((s) => s.name)).toContain("On hold");
  expect(file.states.find((s) => s.name === "On hold")).toMatchObject({ group: "unstarted", color: "#E5852A" });
  const others = file.states.length - 1;

  // Import into the other project: the one state it lacks, shown at once in Plane's list.
  await admin.goto(`/${scenario.slug}/settings/projects/${into.id}/states/`);
  await expect(admin.getByRole("button", { name: "Import states" })).toBeVisible();
  await expect(admin.getByText("On hold")).toHaveCount(0);
  await admin.getByLabel("A file to import states from").setInputFiles(path);
  const dialog = admin.getByRole("dialog");
  await expect(dialog.getByText(`States: 1 added, ${others} already there`)).toBeVisible();
  await dialog.getByRole("button", { name: "Close" }).first().click();
  await expect(admin.getByText("On hold")).toBeVisible();

  // Again: nothing more.
  await admin.getByLabel("A file to import states from").setInputFiles(path);
  await expect(dialog.getByText(`States: 0 added, ${others + 1} already there`)).toBeVisible();
  await dialog.getByRole("button", { name: "Close" }).first().click();

  // A file that is not one: refused with the reason.
  await admin.getByLabel("A file to import states from").setInputFiles({
    name: "templates.json",
    mimeType: "application/json",
    buffer: Buffer.from(JSON.stringify({ teamos_setup: 1, templates: [] })),
  });
  await expect(
    admin
      .getByRole("region", { name: "Notifications" })
      .getByText("This file holds no states: export one from a page like this one.")
      .first()
  ).toBeVisible();

  const trail = await admin.evaluate(async (slug) => {
    const answer = await fetch(`/api/teamos/workspaces/${slug}/audit/?area=project&limit=1`, {
      credentials: "include",
    });
    return ((await answer.json()) as { entries: { summary: string }[] }).entries.map((e) => e.summary);
  }, scenario.slug);
  expect(trail).toEqual([`Added the state "On hold" to the ${into.name} project, from a setup file`]);

  // A member of the workspace who is not an admin of the project neither exports nor imports its states.
  const page = await signedIn(other.key);
  await page.goto(`/${scenario.slug}/teamos/`);
  const refused = await page.evaluate(
    async ({ slug, id }) => {
      const answer = await fetch(`/api/teamos/workspaces/${slug}/projects/${id}/states/file/`, {
        credentials: "include",
      });
      return { status: answer.status, error: ((await answer.json()) as { error: string }).error };
    },
    { slug: scenario.slug, id: from.id }
  );
  expect(refused).toEqual({
    status: 403,
    error: `Only an admin of the ${from.name} project, or of the workspace, exports and imports its states.`,
  });
});
