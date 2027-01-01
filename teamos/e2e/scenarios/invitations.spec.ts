import { expect, test } from "../fixtures";

/**
 * Invitations in Plane's Members settings: a pending one says when it expires, and "Resend invite" in its menu
 * replaces it with a new one, valid for 7 days again, whose earlier link no longer opens: its page says why. An expired invitation
 * cannot be made here (it takes 7 days); the backend tests cover it, and the job that removes it.
 */
test("A pending invitation says when it expires, and can be sent again", async ({ scenario, signedIn }) => {
  const email = `invited-${Date.now().toString(36)}@e2e.teamos.invalid`;
  const admin = await signedIn("admin");
  await admin.goto(`/${scenario.slug}/settings/members/`);
  const invite = (row: Record<string, unknown>) =>
    admin.evaluate(
      async ({ slug, row }) => {
        const answer = await fetch(`/api/workspaces/${slug}/invitations/`, {
          method: "POST",
          credentials: "include",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ emails: [row] }),
        });
        return { status: answer.status, body: await answer.json() };
      },
      { slug: scenario.slug, row }
    );
  // The name is typed when inviting, and the account set up from the link takes it (ADR 0022).
  expect(await invite({ email, role: 15, first_name: " " })).toEqual({
    status: 400,
    body: { error: `Type the first name of each person you invite: ${email}.`, code: "NAME_NEEDED" },
  });
  expect((await invite({ email, role: 15, first_name: "Nia", last_name: "Okafor" })).status).toBe(200);
  const pending = () =>
    admin.evaluate(async (slug) => {
      const answer = await fetch(`/api/teamos/workspaces/${slug}/invitations/`, { credentials: "include" });
      return (await answer.json()) as { valid_days: number; invitations: { id: string; email: string }[] };
    }, scenario.slug);
  const before = (await pending()).invitations.find((row) => row.email === email);
  expect(before).toBeTruthy();

  await admin.reload();
  // The innermost row that holds the address: Plane's invitation row.
  const row = admin
    .locator("div.group")
    .filter({ has: admin.getByRole("heading", { name: email, exact: true }) })
    .last();
  await expect(row.getByText("Expires in 7 days")).toBeVisible();
  await expect(row.getByText("Pending")).toBeVisible();

  await row.getByRole("button", { name: "More actions" }).click();
  await admin.getByRole("menuitem", { name: "Resend invite" }).click();
  await expect(
    admin.getByText(
      `A new invitation was sent to ${email}, valid for 7 days. The link in the earlier email no longer works.`
    )
  ).toBeVisible();
  await expect(row.getByText("Expires in 7 days")).toBeVisible();

  const after = await pending();
  const renewed = after.invitations.filter((invitation) => invitation.email === email);
  expect(renewed).toHaveLength(1);
  expect(renewed[0].id).not.toBe(before!.id);
  // Plane's own link, by the invitation's id, is switched off: the link in the email is a token (ADR 0022).
  const oldLink = await admin.evaluate(
    async ({ slug, id }) => {
      const answer = await fetch(`/api/workspaces/${slug}/invitations/${id}/join/`);
      return { status: answer.status, body: await answer.json() };
    },
    { slug: scenario.slug, id: renewed[0].id }
  );
  expect(oldLink).toMatchObject({ status: 410, body: { error_code: "OLD_INVITATION_LINK" } });
  // The Members page has no Copy link: TeamOS keeps only a hash of the link.
  await row.getByRole("button", { name: "More actions" }).click();
  await expect(admin.getByRole("menuitem", { name: "Copy link" })).toHaveCount(0);
  await admin.keyboard.press("Escape");
  // A link that matches nothing says so.
  await admin.goto("/invite/not-a-real-token/");
  await expect(admin.getByText("This invitation link does not open")).toBeVisible();

  // Somebody who is not an admin of the workspace sees no invitations, and is told why.
  const member = scenario.people.find((p) => p.plane_role === "member");
  if (!member) throw new Error(`${scenario.company.id} has no member.`);
  const page = await signedIn(member.key);
  await page.goto(`/${scenario.slug}/teamos/`);
  const refused = await page.evaluate(async (slug) => {
    const answer = await fetch(`/api/teamos/workspaces/${slug}/invitations/`, { credentials: "include" });
    return { status: answer.status, error: ((await answer.json()) as { error: string }).error };
  }, scenario.slug);
  expect(refused).toEqual({
    status: 403,
    error: "Only an admin of the workspace sees its invitations and sends them again, as in Plane's Members settings.",
  });
});
