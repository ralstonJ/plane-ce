# TeamOS in God mode

God mode is Plane's instance admin app (`apps/admin/`, served at `/god-mode/`), where the instance admin sets up the whole installation: its name, mail, sign-in, workspaces. The settings of TeamOS that belong to the whole installation, rather than to one workspace, go there too: `apps/admin/teamos/`. They are built into Plane's God mode image and use its sign-in check, sidebar, header and components, so they add no service and no second app.

## How it joins God mode

Marked lines in Plane's files:

| Plane file                                                   | Lines                                                                                                                                                                                                                                                                                                                                                           |
| ------------------------------------------------------------ | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `apps/admin/app/routes.ts`                                   | `import { teamosAdminRoutes } from "../teamos/routes";`, and `...teamosAdminRoutes,` after God mode's own pages inside its dashboard layout                                                                                                                                                                                                                     |
| `apps/admin/hooks/use-sidebar-menu/index.ts`                 | `import { TEAMOS_SIDEBAR_MENU_LINKS } from "@/teamos/menu";`, and `...TEAMOS_SIDEBAR_MENU_LINKS,` after God mode's own entries                                                                                                                                                                                                                                  |
| `apps/admin/components/common/header/extended.ts`            | `import { TEAMOS_HEADER_SEGMENT_LABELS } from "@/teamos/menu";`, and `EXTENDED_HEADER_SEGMENT_LABELS` is `{ ...TEAMOS_HEADER_SEGMENT_LABELS }` instead of Plane's empty object                                                                                                                                                                                  |
| `apps/admin/app/(all)/(dashboard)/workspace/page.tsx`        | `useTeamosWorkspaceLimit()`; "Create workspace" only while there is room, in a `TEAMOS: begin` / `end` block; `<TeamosWorkspaceLimitNote />` under it ([Workspaces](#workspaces))                                                                                                                                                                               |
| `apps/admin/app/(all)/(dashboard)/workspace/create/page.tsx` | The form inside `<TeamosWorkspaceLimitGate>`, in a block ([Workspaces](#workspaces))                                                                                                                                                                                                                                                                            |
| `apps/admin/app/(all)/(dashboard)/workspace/create/form.tsx` | The import of `TeamosCompanyFields` and `useTeamosCompanyFields`, `const teamosCompany = useTeamosCompanyFields();`, `<TeamosCompanyFields company={teamosCompany} />` under Plane's fields, and `createWorkspace({ ...formData, ...teamosCompany.payload })` in a block with Plane's call commented out, and the Create workspace button's `disabled={!isValid |     | !teamosCompany.ready}`in a block with Plane's`disabled={!isValid}` commented out ([The company](#the-company)). A refused create says "Workspace could not be created: " and the server's reason (`reasonOf`) instead of "Please try again.", in a block. Here and in `workspace/page.tsx`, a marked `oxlint-disable-next-line promise/always-return`above a`.then` of Plane's own: the commit hook lints every staged file whole, with warnings as errors, and these lines of Plane's warn |
| `apps/admin/components/instance/setup-form.tsx`              | The import of `setupRefusal`, `teamosRefusal` from the address, and its banner in a block: why the setup form was sent back ([Who sets it up](#who-sets-it-up))                                                                                                                                                                                                 |
| `apps/admin/app/(all)/(home)/sign-in-form.tsx`               | The import of `TeamosForgotPassword`, and it under Password in a block: a way back in without the password ([Forgot password](#forgot-password))                                                                                                                                                                                                                |

God mode has no list of added routes, as the web app has (`extended.ts`), so the route goes into `app/routes.ts` itself, as one marked line. Its header names each page from the segments of the address, from Plane's labels and the extended ones (`extended.ts`, which Plane ships empty); without ours the page would be called "TEAMOS".

## Routes

```
./(all)/(dashboard)/layout.tsx    God mode: signed in as the instance admin, its sidebar and header
  ../teamos/app/layout.tsx        ours: the error view
    people                        ../teamos/app/people/page.tsx
```

A TeamOS page therefore checks the instance admin's sign-in exactly as God mode's own settings pages do (General, Email, Workspaces). Route files are named from God mode's `app/` folder, where React Router reads them, so ours start with `../teamos/`.

## Files

| File                                                                              | What it is                                                                                                                                                                                                                                                                                   |
| --------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `apps/admin/teamos/routes.ts`                                                     | `teamosAdminRoutes`, our pages, inside God mode's dashboard layout                                                                                                                                                                                                                           |
| `apps/admin/teamos/menu.ts`                                                       | `TEAMOS_SIDEBAR_MENU_LINKS`, our entries in God mode's menu, and `TEAMOS_HEADER_SEGMENT_LABELS`, what its header calls our pages                                                                                                                                                             |
| `apps/admin/teamos/app/layout.tsx`                                                | The layout of every TeamOS page in God mode. Its `ErrorBoundary` shows the error view                                                                                                                                                                                                        |
| `apps/admin/teamos/workspace-limit.tsx`                                           | `readWorkspaceLimit()` (`GET /api/teamos/instances/workspace-limit/`, with God mode's session), `useTeamosWorkspaceLimit()`, `TeamosWorkspaceLimitNote` and `TeamosWorkspaceLimitGate`, which God mode's own workspace pages use                                                             |
| `apps/admin/teamos/components/page-error.tsx`                                     | The error view, and `reasonOf(error)`, as in the web app ([web.md](web.md#when-a-page-fails))                                                                                                                                                                                                |
| `apps/admin/teamos/setup-refusal.ts`                                              | `setupRefusal(code)`: the words for the setup form's `teamos_refusal` ([Who sets it up](#who-sets-it-up))                                                                                                                                                                                    |
| `apps/admin/teamos/components/company-fields.tsx`                                 | `useTeamosCompanyFields()` (the answers, the lists from `GET /api/teamos/instances/company-choices/`, and `payload`, what the create request carries) and `TeamosCompanyFields`, the Create workspace form's questions about the company, with `weekProblem()` ([The company](#the-company)) |
| `apps/admin/teamos/people.ts`                                                     | `useInstancePeople()`, `reviewPerson()` and `invitePerson()` (`GET`, `POST /api/teamos/instances/people/`), and `addDepartment()`, `addLevel()` and `addRole()` (`POST /api/teamos/instances/structure/…/`), with God mode's session ([People](#people))                                     |
| `apps/admin/teamos/components/invite-person.tsx`                                  | `InvitePerson`, the People page's form and its review ([People](#people))                                                                                                                                                                                                                    |
| `apps/admin/teamos/components/new-structure.tsx`                                  | `NewDepartment` and `NewRole`, the People form's own adds of a department, a level and a role ([People](#people))                                                                                                                                                                            |
| `apps/admin/teamos/components/email-settings.tsx`                                 | `TeamosEmailSettings`, the body of God mode › Email: SMTP (Plane's form) or Microsoft 365, and the Microsoft 365 form ([Email](#email))                                                                                                                                                      |
| `apps/admin/teamos/app/two-factor/page.tsx`, `apps/admin/teamos/two-factor.ts`    | God mode › Two-factor sign-in: the switch, who has it on, and resets ([Two-factor sign-in](#two-factor-sign-in))                                                                                                                                                                             |
| `apps/admin/teamos/app/second-step/`, `apps/admin/teamos/components/second-step/` | `/god-mode/second-step/`, the code of a sign-in to God mode, outside its dashboard; the component is the same file as the web app's                                                                                                                                                          |

Our code imports God mode's with God mode's own alias, `@/` for `apps/admin/`, so ours is `@/teamos/…`. Pages use God mode's `PageWrapper` (a title, a description and the page), so they look like its own settings pages.

## In God mode's menu

"People" is the last entry of God mode's menu, after "Images in Plane", with Plane's members icon; its tooltip says "Invite someone and place them in the org chart.". It is drawn by God mode's own menu, so it looks and acts like the others: marked as the current page on `/god-mode/people/`, an icon only when the menu is folded, and the menu closes after a click on a narrow screen. A feature with a God mode page of its own adds an entry to `TEAMOS_SIDEBAR_MENU_LINKS` and a label to `TEAMOS_HEADER_SEGMENT_LABELS`.

## Workspaces

Workspaces are created in God mode only, and an installation holds one unless `TEAMOS_MAX_WORKSPACES` in `plane.env` says another number ([backend.md](backend.md#workspaces), [ADR 0007](adr/0007-workspaces-in-god-mode-only.md)). God mode reads the limit; it does not change it.

- **God mode › Workspaces** has no "Create workspace" once the installation holds as many workspaces as it may, and says why ("This installation is limited to one workspace and it already exists. Another workspace cannot be created. To work in an existing one, ask the instance admin for an invitation."). Its create page (`/god-mode/workspace/create`) shows that instead of the form, and a refused create shows the server's reason in its toast.

### The company

God mode's Create workspace form, where the workspace's name is first set, also asks about the company under Plane's fields, in a "Company" group (`TeamosCompanyFields`), so the workspace starts set up ([backend.md](backend.md#the-company-at-creation), [ADR 0015](adr/0015-company-answers-on-create-workspace.md)):

- **Time zone**, a search list of every time zone, starting at the computer's own ("Starts at this computer's time zone; pick the one the company works in."). It is Plane's own time zone of the workspace; one Plane does not know is not sent, and the workspace keeps Plane's default (UTC).
- **Industry**, under Time zone in the left column, required ("Pick the industry" until one is picked). Industry and Working days and hours are both sent, and the server refuses a create without them ("Industry: pick one from the list.", "Industry: required."); when the lists could not be read neither is sent, and the workspace starts with none.
- **Working days and hours**, beside them: a button per day, M T W T F S S, Monday to Friday pressed by default, the hours on one line (09:00 to 18:00). With no day pressed, or an end not after the start, it says so in red under them ("Pick at least one working day.", "The working day ends after it starts.").

**Create workspace** stays off until Time zone (one of the list), Industry and the working week (a day pressed, the end after the start) are filled in, as well as Plane's own fields; the three are marked required (`*`). The lists come from `GET /api/teamos/instances/company-choices/` (for the instance admin); until they are read only the working week shows, and if they cannot be read the form says why and that they can be set later. The answers go with Plane's fields in the one create request. A refused one keeps the form as it was, and the toast says "Workspace could not be created: " and the reason ("Industry: pick one from the list.", "Working days and hours: the day ends after it starts."); no workspace is made. Later they are changed on the workspace's General settings page ([web.md](web.md#company-settings)).

## People

**God mode › TeamOS › People** invites someone new to a workspace and places them in its org chart in one save: email, name, workspace access (Member, Admin or Guest), department, role, who they report to and start date. **Review** shows where they land and who their manager will be; **Invite and add** sends the invitation and adds them. The instance admin must be a member of the workspace (only they edit its chart), and an admin of it to invite; otherwise the page shows why.

What a person needs and the workspace does not have yet is added from the form, as TeamOS › Structure adds it (and written to the audit trail the same way), then chosen:

- **Department** ends with "+ New department…": a name, then **Add department**.
- **Role** ends with "+ New role in this department…": a name, a short description (optional, as in TeamOS › Structure), a level (or "+ New level…", added at the bottom), and the role it reports to in the role map ("No one", or a role on a higher level). A department's first role becomes its lead role.
- **Reports to** ends with "+ New role to report to…": the same, in any department, on a level above the person's role ("+ New level, just above theirs…" adds one directly above it).

A refused add shows the server's reason in its panel ("There is already a department called "Claims".") and nothing is chosen. A new level stays when its role is then refused, and is chosen, so a second try does not add it twice. A workspace with no roles yet says so, with a link to TeamOS › Structure, and the form still works from nothing.

## Who sets it up

The super admin, the service provider's instance admin, is made when the api starts, from `TEAMOS_ADMIN_EMAIL` and `TEAMOS_ADMIN_PASSWORD` in `plane.env` ([deploy README](../deploy/README.md), [ADR 0023](adr/0023-super-admin-from-plane-env.md)). God mode is then already set up: `/god-mode/` shows its sign-in, and the super admin signs in there with that address and password. Nobody fills in the setup form.

Only the super admin invites another instance admin, a "super user" for the company that uses the service: from the web app's Members settings, with **Super user (instance admin)** ticked on an address invited as Admin ([web.md](web.md#members-settings)). Whoever accepts becomes an instance admin, with God mode. Nobody can remove the super admin as an instance admin.

Where the super admin could not be made (the password missing, say; the api's log says why), the setup form is used as in Plane, and `TEAMOS_ADMIN_EMAIL` still decides who may send it (`apps/api/plane/teamos/instance_setup.py`, [backend.md](backend.md#the-instance-admins-place)):

- **Another address** goes back to the form, with what was typed except the password, and the banner says "Invalid address. Please contact your admin." It names neither the setting nor the address that is set.
- **A setting that is not an address** lets nobody, with the same words on the form; the api's log says "TEAMOS_ADMIN_EMAIL is not an email address: nobody can set up God mode until it is corrected."
- **Left empty**, Plane's own way stays. Once the instance admin exists, Plane refuses the form anyway ("Admin already exists"), so the setting no longer matters.
- **The words** are the admin app's (`setup-refusal.ts`): the server sends only a code, `teamos_refusal` (`not_admin_email`, `bad_admin_email`), so a link cannot put words of its own on God mode's page. Plane's own refusals on this form (an address already in use, a weak password) stay as Plane has them.

The form no longer asks for a code emailed to the address ([ADR 0018](adr/0018-god-mode-setup-checks-the-address-first.md) is replaced there by ADR 0023).

## Email

**God mode › Email** asks first how TeamOS sends email ([ADR 0025](adr/0025-email-through-microsoft-graph.md)):

- **SMTP server**: Plane's own form, unchanged (host, port, security, username and password). Gmail, a mail relay or a service such as SendGrid.
- **Microsoft 365**: through Microsoft Graph, with an app registration in the company's Entra ID instead of an SMTP password. The form asks for the **Directory (tenant) ID**, the **Application (client) ID**, the **Client secret** (its Value, stored encrypted), the date the secret **expires** (optional), the **mailbox** to send from and the **sender name**. From 30 days before that date God mode warns that email will stop, and says so once it has.

Picking one only shows its form: TeamOS keeps sending the old way until that form is saved. **Send test email** sends with the saved settings, so Microsoft 365's is ready after saving; a refusal shows Microsoft's reason in words (a wrong or expired secret, an app that is not allowed to send as the mailbox, a mailbox that does not exist). Turning email off forgets the Microsoft 365 app too. It also blanks Plane's port; Plane's senders read the port as a number whichever way mail goes, so saving Microsoft 365 sets it to 587, and an empty port is read as 587 (Plane's default, in a marked line of `get_email_configuration()`).

What the company's Microsoft 365 admin sets up first:

1. Entra ID › App registrations › New registration, single tenant, no redirect URI.
2. Certificates & secrets › New client secret: copy its Value and note when it expires. Email stops when it does; make a new one before then and paste it here.
3. In Exchange Online PowerShell, give the app the `Application Mail.Send` role scoped to the sending mailbox (RBAC for Applications): `New-ServicePrincipal`, `New-ManagementScope`, `New-ManagementRoleAssignment`. Don't also grant `Mail.Send` under the app's API permissions in Entra ID: Entra's grant and Exchange's add up, so it would let the app send as anyone in the tenant.

How it works: Plane builds every email with Django's `get_connection(...)` and names no backend, so all of them go through `settings.EMAIL_BACKEND`, which is `plane.teamos.mail.EmailBackend`. It reads `EMAIL_PROVIDER` and hands each email to Django's SMTP backend or to `GraphEmailBackend`, which signs in with the client-credentials flow (one token an hour per app, kept in the process) and posts each email to `POST /v1.0/users/{mailbox}/sendMail`. While Microsoft 365 sends, `EMAIL_HOST` holds `graph.microsoft.com`, so Plane's own checks for "is email set up?" still answer yes. Attachments go up to 3 MB in all. The keys (`EMAIL_PROVIDER`, `GRAPH_TENANT_ID`, `GRAPH_CLIENT_ID`, `GRAPH_CLIENT_SECRET`, `GRAPH_SECRET_EXPIRES_ON`) are God mode settings like Plane's, loaded from `plane.env` the first time Plane starts.

## Two-factor sign-in

After the password or the emailed code, a person types a 6-digit code from an authenticator app on their phone ([ADR 0028](adr/0028-two-factor-sign-in.md)). It covers the web app, public boards, invitation links and God mode.

- **For yourself**: in the web app, Profile › Security › Two-factor sign-in.
- **For everyone**: **God mode › Two-factor sign-in › Require it for everyone** (off at first). Whoever has no app yet sets one up at their next sign-in. People already signed in stay signed in, so ask everyone to sign in again soon after: until someone has set up their app, their password alone is enough to set one up.
- **Lost phone**: a recovery code, shown when the app was set up, signs in once. Without one, an instance admin presses Reset beside the person in God mode, after checking that it is really them. Only the super admin resets another instance admin, and nobody resets themselves there.
- **Nobody can get into God mode**: on the server, `docker compose … exec api python manage.py teamos_reset_two_factor <email>`.
- Five wrong codes lock it for 15 minutes. "Don't ask again in this browser" lasts 30 days.

`TEAMOS_REQUIRE_TWO_FACTOR` in `plane.env` sets the switch the first time a version with it starts; after that God mode does. Keep `SECRET_KEY`: with another one, nobody's codes are right any more.

## Forgot password

God mode signs in with a password, and Plane gives it no reset. Under Password, TeamOS adds **Forgot password?** (`apps/admin/teamos/forgot-password.tsx`), which opens Plane's own reset in the web app, `/accounts/forgot-password`, with the address typed carried over. The instance admin's God mode password is the one of their Plane account, so the link Plane emails sets the password they sign in to God mode with; Plane then opens the web app's sign-in, and they go back to `/god-mode/`. It needs mail (God mode › Email). Whoever runs the installation can also set it from the server: `docker exec -it <api container> python manage.py reset_password`.

In the web app, Plane's own password form has "Forgot your password?": God mode › Authentication › Passwords is on, as TeamOS sets it ([ADR 0019](adr/0019-passwords-in-the-web-app-too.md)), for whoever has set a password; everyone else signs in by code.

## When a page fails

A TeamOS page in God mode that fails shows "This page could not be shown" and the real reason, inside God mode's sidebar and header, with a Reload button, as in the web app. God mode's own error page says only "Something went wrong."; ours never does.

## Checks

The same as God mode's, run from the top of the repository with Plane's pnpm version:

```bash
pnpm turbo run check:types --filter=admin
pnpm exec oxlint apps/admin/teamos apps/admin/app/routes.ts apps/admin/hooks/use-sidebar-menu/index.ts apps/admin/components/common/header/extended.ts "apps/admin/app/(all)/(dashboard)/workspace" apps/admin/components/instance/setup-form.tsx
pnpm exec oxfmt --check apps/admin/teamos apps/admin/app/routes.ts apps/admin/hooks/use-sidebar-menu/index.ts apps/admin/components/common/header/extended.ts "apps/admin/app/(all)/(dashboard)/workspace" apps/admin/components/instance/setup-form.tsx
pnpm turbo run build --filter=admin
```

CI runs the type check on every pull request (`.github/workflows/teamos-ci.yml`, "types"), and builds the God mode image.
