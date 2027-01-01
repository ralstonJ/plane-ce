/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

/** The answers of /api/teamos/, as apps/api/plane/teamos/ writes them. */

export type TTeamosPlaneRole = "admin" | "member" | "guest";
export type TTeamosAssignScope = "own" | "named" | "any";
export type TTeamosVisibilityScope = "self" | "own" | "below" | "all";
/** Where a permission comes from: the person's role, their level, the rules for everyone, or Plane. */
export type TTeamosPermissionSource = "role" | "level" | "auto" | "admin" | "not_in_chart" | "plane_role";

export type TTeamosPermissions = {
  can_create_tickets: boolean;
  can_create_projects: boolean;
  can_assign: boolean;
  can_reassign: boolean;
  can_edit_chart: boolean;
  assign_scope: TTeamosAssignScope;
  assign_departments: string[];
  visibility_scope: TTeamosVisibilityScope;
};

export type TTeamosPermission =
  | "can_create_tickets"
  | "can_create_projects"
  | "can_assign"
  | "can_reassign"
  | "can_edit_chart";

/** GET /api/teamos/workspaces/<slug>/me/: what the signed-in person may do in a workspace. */
export type TTeamosAccess = {
  plane_role: TTeamosPlaneRole;
  person: {
    id: string;
    full_name: string;
    role: { id: string; name: string };
    department: { id: string; name: string } | null;
  } | null;
  permissions: TTeamosPermissions;
  sources: Record<keyof TTeamosPermissions, TTeamosPermissionSource>;
  /** A member (or guest) who reads projects, cycles, work items and dashboards, and changes a status (ADR 0021). */
  reads_only: boolean;
  /** null: every department. */
  visible_departments: string[] | null;
  /** null: any department. */
  assignable_departments: string[] | null;
};

/** The settings a level or a role sets itself. null: not set here (the level's value, or automatic). */
export type TTeamosSettings = {
  can_create_tickets: boolean | null;
  can_create_projects: boolean | null;
  can_assign: boolean | null;
  can_reassign: boolean | null;
  can_edit_chart: boolean | null;
  assign_scope: TTeamosAssignScope | null;
  visibility_scope: TTeamosVisibilityScope | null;
  /** With assign_scope "named": the departments, besides its own, a holder may assign to. */
  assign_departments: string[];
};

export type TTeamosSetting = keyof TTeamosSettings;

export type TTeamosChartPerson = { id: string; full_name: string };

/** One step of the company's ladder; rank 1 is the top. */
export type TTeamosLevel = {
  id: string;
  name: string;
  rank: number;
  role_count: number;
  settings: TTeamosSettings;
};

export type TTeamosDepartment = {
  id: string;
  name: string;
  lead_role_id: string | null;
  /** Who answers for the lead role today (its holder, its acting holder, or the holder above). */
  lead_person: TTeamosChartPerson | null;
  /** The department above: the department of the role the lead role reports to. */
  parent_id: string | null;
  /** The department names from the top down to this one. */
  path: string[];
  role_count: number;
  member_count: number;
};

export type TTeamosRole = {
  id: string;
  name: string;
  /** A short description of the job. */
  description: string;
  /** False once deactivated: those who hold it keep it, and nobody new is given it. */
  is_active: boolean;
  /** How many people hold it today. */
  member_count: number;
  department_id: string;
  level_id: string;
  reports_to_role_id: string | null;
  acting_person: TTeamosChartPerson | null;
  holders: TTeamosChartPerson[];
  /** Its department's lead role. */
  is_lead: boolean;
  /** Other roles report to it, or it leads a department. */
  leads_others: boolean;
  settings: TTeamosSettings;
  /** What a holder may do, and where each value comes from. */
  permissions: TTeamosPermissions;
  sources: Record<keyof TTeamosPermissions, TTeamosPermissionSource>;
};

/** GET /api/teamos/workspaces/<slug>/structure/: levels top first, departments and roles by name. */
/** The company's word for a step of the ladder, from its settings ("Level" when it set none). */
export type TTeamosTerms = { level: string; levels: string };

export type TTeamosStructure = {
  can_edit: boolean;
  /** The instance admin or a workspace admin: may give people a role, not change the structure. */
  can_assign: boolean;
  /** What the company calls a level: the Structure page's labels use it. */
  terms: TTeamosTerms;
  /** Why the signed-in person may not change it, or null when they may. */
  edit_refusal: string | null;
  levels: TTeamosLevel[];
  departments: TTeamosDepartment[];
  roles: TTeamosRole[];
  /** Who is in the chart today. */
  people: (TTeamosChartPerson & { role_id: string })[];
};

/** The answer to a change of the structure: the whole structure as it now is. */
export type TTeamosStructureChange = {
  structure: TTeamosStructure;
  /** The id of what was added. */
  id?: string;
  /** The levels a typed ladder added. */
  added?: string[];
  /** How many roles a merge or a split moved. */
  moved?: number;
};

/** Whether a person is in the chart today, is due to start, or has left. */
/** invited: added with an invitation, and in the chart once they join. */
export type TTeamosPersonStatus = "active" | "invited" | "upcoming" | "left";

type TTeamosNamed = { id: string; name: string };

/** A person as a list or a card shows them. image_url is their Plane login's profile picture. */
export type TTeamosPersonCard = {
  id: string;
  full_name: string;
  status: TTeamosPersonStatus;
  role: TTeamosNamed | null;
  department: TTeamosNamed | null;
  image_url: string | null;
};

/** A person with everything their profile shows. */
export type TTeamosPerson = TTeamosPersonCard & {
  level: TTeamosNamed | null;
  /** The role they report to: their own, else what the role map says. */
  reporting_role: TTeamosNamed | null;
  /** Their own reporting role, only when it differs from the role map. */
  reports_to_role_id: string | null;
  /** Their manager chosen by hand (anyone on a higher level), while it holds; null when the role map decides. */
  reports_to_person_id: string | null;
  manager: TTeamosPersonCard | null;
  start_date: string;
  end_date: string | null;
  /** Shown to whoever may edit the chart, and to the person themself; otherwise null. */
  email: string | null;
  /** The name of their Plane login, when it is linked and a member of the workspace. */
  login: string | null;
  /**
   * linked: their login is a member of the workspace; gone: it is no longer one; waiting: the member who
   * joins with their email is linked to them; none: no login, and none is linked by email.
   */
  login_state: TTeamosLoginState;
  /** For whoever may edit the chart; otherwise null. */
  user_id: string | null;
  /** For whoever may edit the chart: false once a login was taken off by hand. */
  link_by_email: boolean | null;
};

export type TTeamosLoginState = "linked" | "gone" | "waiting" | "none";

/** An invitation to the workspace that nobody in the chart has the email of. */
export type TTeamosInvitation = { email: string; sent_at: string };

/** A role as the add and edit forms offer it. */
export type TTeamosPeopleRole = {
  id: string;
  name: string;
  department: TTeamosNamed;
  level: TTeamosNamed & { rank: number };
  reports_to_role_id: string | null;
  /** False once deactivated: those who hold it keep it, and nobody new is given it. */
  is_active: boolean;
};

/** A member of the workspace who is not in the chart yet: a parked login. */
export type TTeamosCandidate = { user_id: string; name: string; email: string; image_url: string | null };

/** GET …/people/: the people in the chart; roles and can_be_added only for whoever may edit it. */
export type TTeamosPeople = {
  can_edit: boolean;
  /** The instance admin or a workspace admin: may change someone's role, reporting role and manager (ADR 0020). */
  can_place: boolean;
  edit_refusal: string | null;
  today: string;
  /** The reader's own person, in the chart or not yet; null for a login outside it. */
  me_id: string | null;
  people: TTeamosPerson[];
  roles?: TTeamosPeopleRole[];
  can_be_added?: TTeamosCandidate[];
  /** For an editor: people invited to the workspace who are not in the chart, newest first. */
  invited?: TTeamosInvitation[];
  /** For an editor: the role changes waiting for their day. */
  planned_moves?: (TTeamosPlannedMove & { full_name: string })[];
};

/** GET …/people/<id>/: a profile. */
export type TTeamosProfile = {
  can_edit: boolean;
  /** As TTeamosPeople's: "Change" with the role, reporting role and manager only, for a workspace admin. */
  can_place: boolean;
  /** The reader may read this person's goals and marks: their own, or anyone's for an admin. */
  reads_goals: boolean;
  person: TTeamosPerson;
  department_path: string[];
  reports: TTeamosPersonCard[];
  team: TTeamosPersonCard[];
  /** For the person, whoever is above them, and editors; otherwise null. Newest first. */
  history: TTeamosHistoryEntry[] | null;
  planned_move: TTeamosPlannedMove | null;
};

/** A role change waiting for its day; the scheduled job makes it then. */
export type TTeamosPlannedMove = {
  id: string;
  person_id: string;
  role_name: string | null;
  department_name: string | null;
  effective_date: string;
};

/** A line of a person's history. */
export type TTeamosHistoryEntry = {
  id: string;
  kind: "join" | "move" | "leave" | "return";
  /** "Joined", "Role change", "Leaves", "Returned" */
  change: string;
  role_name: string | null;
  department_name: string | null;
  effective_date: string;
  state: "done" | "planned" | "cancelled";
  /** Who made the change, or "System". */
  changed_by: string;
};

/** The review step: where a person lands and who their manager will be, before anything is saved. */
export type TTeamosPersonReview = {
  /** null for someone whose role has been retired since they left. */
  role: TTeamosNamed | null;
  level: TTeamosNamed | null;
  department: (TTeamosNamed & { path: string[] }) | null;
  reports_to_role: TTeamosNamed | null;
  default_reports_to_role_id: string | null;
  manager: { id: string; full_name: string; role: string } | null;
  notes: string[];
  /** Adding: the day they join the chart, when it is after today. */
  starts_on?: string | null;
  /** Adding: their email, and the name of the login linked now (null: linked when they join). */
  email?: string;
  login?: string | null;
  /** Changing: whether their role or reporting role changes. */
  moving?: boolean;
  /** Changing: the day a move takes effect, and whether that is today (or earlier). */
  effective_date?: string;
  applies_now?: boolean;
  /** Changing: their end date as it would be. */
  end_date?: string | null;
};

/** Every refusal of our API has this shape (apps/api/plane/teamos/errors.py). */
export type TTeamosErrorBody = {
  error: string;
  code: string;
  rule?: string;
  fields?: Record<string, string>;
};

/** A person on My chart: in the chart today. */
export type TTeamosChartCard = TTeamosPersonCard & {
  level: { id: string; name: string; rank: number | null };
  /** Who they report to today; null at the top of the chart. */
  manager_id: string | null;
  /** Their manager was chosen by hand; otherwise they follow the role map. */
  manager_chosen: boolean;
};

/** A department on My chart: its path from the top, and who leads it today. */
export type TTeamosChartDepartment = { id: string; name: string; path: string[]; lead_person_id: string | null };

/** GET …/chart/: the org chart of today, and the reader's own place in it (null when they are not in it). */
export type TTeamosChart = {
  today: string;
  can_edit: boolean;
  me_id: string | null;
  people: TTeamosChartCard[];
  departments: TTeamosChartDepartment[];
};

/** A row of the audit trail (GET …/audit/), newest first. */
export type TTeamosAuditEntry = {
  id: string;
  at: string;
  /** Who made the change; "System" for TeamOS itself. */
  actor: { id: string | null; name: string };
  area: string;
  action: string;
  entity_type: string;
  entity_id: string | null;
  summary: string;
  before: unknown;
  after: unknown;
  /** "plane": a row of Plane's history of the Tasks project's work items, with the work item's key. */
  source: "teamos" | "plane";
  key: string | null;
};

/** A page of the audit trail; next_before reads the page below it, and is null on the last. */
export type TTeamosAuditPage = { entries: TTeamosAuditEntry[]; next_before: string | null };

/** An invitation of the workspace (GET …/invitations/): when it was sent, and when it expires. */
export type TTeamosPendingInvitation = {
  id: string;
  email: string;
  role: number;
  sent_at: string;
  expires_at: string;
  expired: boolean;
};

/** GET …/invitations/: the workspace's invitations, newest first, and how many days one is valid for. */
export type TTeamosInvitations = { valid_days: number; invitations: TTeamosPendingInvitation[] };

/** POST …/invitations/<id>/resend/: the new invitation, and what to tell the admin. */
export type TTeamosResentInvitation = {
  invitation: TTeamosPendingInvitation;
  valid_days: number;
  message: string;
};

/** GET …/instance-admins/: the members who are instance admins, whose place in the workspace is locked. */
export type TTeamosInstanceAdmins = {
  user_ids: string[];
  is_super_user?: boolean;
  /** The super admin, the service provider's instance admin (ADR 0023): shown as "Super admin". */
  super_admin_ids?: string[];
  /** The signed-in user is the super admin, who alone invites a super user. */
  is_super_admin?: boolean;
};

/** GET /api/teamos/workspaces/<slug>/designations/: each member's role in the chart (apps/api/plane/teamos/designations.py). */
export type TTeamosDesignations = {
  can_assign: boolean;
  assign_refusal: string | null;
  roles: { id: string; name: string; department_name: string; is_active: boolean; member_count: number }[];
  /** By user id: the member's role today. A member who is not in the chart today is not here. */
  members: Record<string, { person_id: string; role_id: string; role_name: string; department_name: string }>;
};

/** A member brought back by Reactivate (apps/api/plane/teamos/members.py). */
export type TTeamosReactivated = { id: string; member_id: string; role: number; is_active: boolean };

/** A field a work item template asks for: one of the workspace's fields, required or not. */
export type TTeamosTemplateField = {
  field_id: string;
  key: string;
  label: string;
  type: "text" | "number" | "date" | "datetime" | "choice";
  required: boolean;
  options: { id: string; label: string }[];
};

/** A role of the org chart with who holds it today, for a template's assignee rule. */
export type TTeamosTemplateRole = {
  id: string;
  name: string;
  department: string | null;
  holders: { user_id: string | null; name: string; in_project: boolean }[];
};

/** A work item template of a project (apps/api/plane/teamos/work_item_templates.py). */
export type TTeamosTemplate = {
  id: string;
  project_id: string;
  name: string;
  about: string | null;
  is_default: boolean;
  title: string | null;
  description_html: string | null;
  state_id: string | null;
  priority: string | null;
  label_ids: string[];
  assignee_ids: string[];
  assignee_required: boolean;
  assignee_role_ids: string[];
  assignee_roles: TTeamosTemplateRole[];
  /** The user ids its role rule lets be assigned; null means anyone. */
  assignee_allowed: string[] | null;
  fields: TTeamosTemplateField[];
  created_at: string;
  updated_at: string;
  updated_by_name: string | null;
};

/** GET …/projects/<id>/templates/: the project's templates, and what they may choose from. */
export type TTeamosTemplates = {
  project: { id: string; name: string; identifier: string };
  can_edit: boolean;
  templates: TTeamosTemplate[];
  options: {
    states: { id: string; name: string; group: string; color: string; is_default: boolean }[];
    labels: { id: string; name: string; color: string }[];
    people: { id: string; name: string; display_name: string; role: number }[];
    roles: TTeamosTemplateRole[];
    fields: TTeamosWorkspaceField[];
  };
  field_types: Record<TTeamosTemplateField["type"], string>;
};

/** Where each part of a work item is in a hook's sender's JSON: "{alert.title}"; fields by the template's keys. */
export type TTeamosHookMapping = Partial<Record<TTeamosHookTarget, string>> & { fields?: Record<string, string> };

export type TTeamosHookTarget =
  | "name"
  | "description"
  | "priority"
  | "start_date"
  | "target_date"
  | "assignees"
  | "state"
  | "external_id"
  | "created_at"
  | "completed_at";

export type TTeamosDeliveryResult = "created" | "updated" | "refused" | "ignored";

/** What a hook's record may do: make or update, only make, only update (a clock-out). */
export type TTeamosHookMode = "upsert" | "create" | "update";

/** How a hook reads its source: JSON as sent, or Notion's pages (apps/api/plane/teamos/intake_sources.py). */
export type TTeamosHookAdapter = "json" | "notion";

/** A sender that signs its body instead of sending the bearer secret. */
export type TTeamosHookSignature = { header: string; prefix: string; encoding: "hex" | "base64" };

/** What a hook pulls on a schedule: a Notion database, or any JSON API. */
export type TTeamosHookPull =
  | { database_id: string; every_minutes: number; enabled: boolean }
  | {
      url: string;
      method: "GET" | "POST";
      body: Record<string, unknown> | null;
      records_path: string | null;
      cursor_path: string | null;
      cursor_param: string | null;
      every_minutes: number;
      enabled: boolean;
    };

/** An inbound webhook of a project (apps/api/plane/teamos/intake_hooks.py). Its secret is never in it. */
export type TTeamosHook = {
  id: string;
  name: string;
  about: string | null;
  template: { id: string; name: string } | null;
  template_removed: boolean;
  mapping: TTeamosHookMapping;
  paused: boolean;
  mode: TTeamosHookMode;
  /** Hooks of the project with the same match key find each other's work items by external id. */
  match_key: string | null;
  adapter: TTeamosHookAdapter;
  records_path: string | null;
  /** Empty: the bearer secret. */
  signature: TTeamosHookSignature | Record<string, never>;
  has_signing_key: boolean;
  has_credentials: boolean;
  /** Notion's token for a new subscription, to paste into Notion; cleared with pending_verification: null. */
  pending_verification_token: string | null;
  /** Empty: the hook does not pull. */
  pull: TTeamosHookPull | Record<string, never>;
  pulled_at: string | null;
  pull_error: string | null;
  pull_since: string | null;
  /** The last pull stopped part-way through a long source: the next one goes on from there. */
  pull_more: boolean;
  /** Where another system sends its deliveries. */
  url: string;
  /** The secret's last four characters. */
  secret_hint: string;
  secret_made_at: string;
  created_by_name: string | null;
  updated_by_name: string | null;
  created_at: string;
  updated_at: string;
  last_delivery: { created_at: string; result: TTeamosDeliveryResult; status: number } | null;
};

/** GET …/projects/<id>/hooks/: the project's hooks, and what a hook's form offers. */
export type TTeamosHooks = {
  project: { id: string; name: string; identifier: string };
  hooks: TTeamosHook[];
  templates: {
    id: string;
    name: string;
    is_default: boolean;
    title: string | null;
    fields: { key: string; label: string; type: string; required: boolean }[];
  }[];
  targets: { key: TTeamosHookTarget; label: string }[];
  modes: { key: TTeamosHookMode; label: string }[];
  adapters: { key: TTeamosHookAdapter; label: string }[];
  limits: {
    rate: string;
    max_delivery_bytes: number;
    max_hooks: number;
    max_records: number;
    pull_every_minutes: [number, number];
  };
};

/** What a hook's form sends. */
export type TTeamosHookInput = {
  name?: string;
  about?: string | null;
  template_id?: string | null;
  mapping?: TTeamosHookMapping;
  paused?: boolean;
  mode?: TTeamosHookMode;
  match_key?: string | null;
  adapter?: TTeamosHookAdapter;
  records_path?: string | null;
  signature?: Partial<TTeamosHookSignature> | Record<string, never>;
  /** Write-only: "" or null removes it. */
  signing_key?: string | null;
  /** Write-only: {token} for Notion, {header, value} for a JSON API; null removes them. */
  credentials?: { token: string } | { header: string; value: string } | null;
  pull?: Partial<TTeamosHookPull> | Record<string, never>;
  pending_verification?: null;
};

/** POST …/hooks/<id>/pull/: what one pull did. more: it read one part of a long source; the next pull goes on. */
export type TTeamosHookPullResult = {
  counts: Record<TTeamosDeliveryResult, number>;
  pages: number;
  error: string | null;
  more: boolean;
};

/** A file as the API takes a table (apps/api/plane/teamos/intake_csv.py): a CSV, or the zip it was exported in,
 * as base64; saved: the day the file was last saved, which says what year a date without one is of. */
export type TTeamosCsvFile = { name: string; content: string; saved: string };

/** A column of a table's file: what its rows hold, and what it would fill ("field": a field of the template). */
export type TTeamosCsvColumn = {
  name: string;
  filled: number;
  samples: string[];
  is_date: boolean;
  /** The samples as dates, as they will be kept; empty when the column is not all dates. */
  read_as: (string | null)[];
  /** Its different values, each with the project's state of that name or the group a new one would get; null when
   * it has too many to be states. */
  values: { value: string; rows: number; state: string | null; group: string }[] | null;
  to: string;
  field: { key: string; label: string; type: string; known: boolean };
};

/** POST …/hooks/csv/ with the file alone: how it reads, and what a plan may choose from. Nothing is made. */
export type TTeamosCsvReading = {
  file: string;
  title: string;
  rows: number;
  year: number;
  columns: TTeamosCsvColumn[];
  found_by: string[];
  names: { hook: string; template: string };
  parts: { key: string; label: string }[];
  field_types: { key: string; label: string }[];
  groups: string[];
  states: { name: string; group: string }[];
  part: number;
};

/** What to make of a table: where each column goes, what a row is found again by, and the group of each new state. */
export type TTeamosCsvPlan = {
  hook: string;
  template: string;
  columns: { name: string; to: string; key: string; label: string; type: string }[];
  found_by: string[];
  states: { name: string; group: string }[];
};

/** POST …/hooks/csv/ with a plan: the hook made for the table, and how many of each thing were made. */
export type TTeamosCsvSetup = { hook: TTeamosHook; made: Record<string, number>; already: Record<string, number> };

/** POST …/hooks/<id>/csv/: what one part of a file's rows did. more: the next request goes on at "next". */
export type TTeamosCsvRows = {
  rows: number;
  start: number;
  next: number;
  more: boolean;
  counts: Record<TTeamosDeliveryResult, number>;
  refused: { row: number; reason: string }[];
};

/** A hook with its secret: the answer that adds one or makes a new secret, the only time the secret is shown. */
export type TTeamosHookWithSecret = { hook: TTeamosHook; secret: string };

/** A delivery in a hook's log, with its result; a refused one has the reason the sender got. */
export type TTeamosDelivery = {
  id: string;
  at: string;
  channel: "push" | "pull";
  status: number;
  result: TTeamosDeliveryResult;
  code: string | null;
  reason: string | null;
  work_item: { id: string; key: string; name: string; url: string; gone: "deleted" | "archived" | null } | null;
  external_id: string | null;
  sender: string | null;
  size: number;
  body_kept: boolean;
};

/** GET …/hooks/<id>/deliveries/: a page of the log, newest first. */
export type TTeamosDeliveries = {
  deliveries: TTeamosDelivery[];
  more: boolean;
  counts: Record<TTeamosDeliveryResult, number>;
};

/** GET …/hooks/<id>/deliveries/<delivery_id>/: one delivery, with what was sent when it was kept. */
export type TTeamosDeliveryDetail = TTeamosDelivery & { body: string | null; body_note: string | null };

/** One of the workspace's fields, which templates, task types and intake templates use (company_fields.py). */
export type TTeamosWorkspaceField = {
  id: string;
  key: string;
  label: string;
  type: TTeamosTemplateField["type"];
  options: { id: string; label: string }[];
};

/** A field as an editor sends it: one of the workspace's (field_id), or a new one (label, type, options). */
export type TTeamosTemplateFieldInput = {
  field_id?: string;
  label?: string;
  type?: string;
  options?: string[];
  required: boolean;
};

/** What a template editor sends: a field is one of the workspace's (field_id) or a new one (label, type, options). */
export type TTeamosTemplateInput = {
  name: string;
  about: string | null;
  is_default: boolean;
  title: string | null;
  description_html: string | null;
  state_id: string | null;
  priority: string | null;
  label_ids: string[];
  assignee_ids: string[];
  assignee_required: boolean;
  assignee_role_ids: string[];
  fields: TTeamosTemplateFieldInput[];
};

/** A template field of a work item, with its value (apps/api/plane/teamos/work_items.py, field_values.py). */
export type TTeamosWorkItemField = {
  field_id: string;
  key: string;
  label: string;
  type: "text" | "number" | "date" | "datetime" | "choice" | "person" | "checkbox";
  options: { id: string; label: string }[];
  /** What a form sends back: text, a number or date as text, an option's or a person's id, true or false. */
  value: string | boolean | null;
  /** The value as a person reads it; empty when the field has none. */
  text: string;
};

/** A template field the project's table of work items may show as a column, and whether this person shows it. */
export type TTeamosFieldColumn = Pick<TTeamosWorkItemField, "field_id" | "key" | "label" | "type" | "options"> & {
  shown: boolean;
};
/** GET …/table-columns/values/: each work item's values by field id, as read (values) and as a form sends them (raw). */
export type TTeamosColumnValues = {
  values: Record<string, Record<string, string>>;
  raw: Record<string, Record<string, string | boolean | null>>;
};

/** What Plane's create request carries for a new work item's template fields ("teamos" in its body). */
export type TTeamosCreateFields = {
  template_id: string | null;
  values: Record<string, string>;
  /** The company goal the new work item is linked to; none when left out. */
  goal_id?: string | null;
};

/** One notification of the TeamOS inbox (notify.as_dict). link: the work item's page, or a page of ours. */
export type TTeamosNotification = {
  id: string;
  kind: string;
  kind_label: string;
  title: string;
  body: string | null;
  task_key: string | null;
  link: string | null;
  channel: TTeamosChannel;
  created_at: string;
  read_at: string | null;
};

/** GET notifications/: the newest first, and how many are unread. */
export type TTeamosInbox = { unread: number; notifications: TTeamosNotification[] };

export type TTeamosChannel = "in_app" | "email" | "both";

/** GET and PATCH notifications/prefs/: the channel, the kinds switched off, and the form's words. */
export type TTeamosNotificationPrefs = {
  channel: TTeamosChannel;
  muted: string[];
  channels: { key: TTeamosChannel; label: string }[];
  email_note: string;
  kinds: { key: string; label: string; help: string; on: boolean }[];
};

/** What "Run the rules now" did (task_rules.run_now): each job's count or "failed: …", in words. */
export type TTeamosRulesRun = {
  ran: Record<string, number | string>;
  summary: string;
  failed: string[];
};

// ---- the Admin page ---------------------------------------------------------------------------------------
/** GET …/admin/setup/ (admin.py): is the workspace ready for tasks. */
export type TTeamosAdminSetup = {
  project: { id: string; name: string; identifier: string; missing: string[] } | null;
  /** An admin of the workspace: picks the Tasks project. */
  can_pick: boolean;
  states: { ready: boolean; missing: string[] };
  people: { in_chart: number; members: number; not_members: string[]; without_login: string[] };
  /** The jobs "Run the rules now" runs. */
  rules: string[];
};

/** What follows a task type (task_types.py). */
export type TTeamosTaskTypeTransition = {
  id: string;
  to_type_id: string;
  to_type: string;
  trigger: "completed" | "cancelled";
  when_option_id: string | null;
  /** "Field: answer", when only that answer leads on. */
  when: string | null;
};

/** A schedule that makes tasks of a type. */
export type TTeamosTaskSchedule = {
  id: string;
  department_id: string | null;
  department: string | null;
  title: string | null;
  frequency: "daily" | "weekly" | "monthly" | "yearly";
  interval: number;
  /** Weekly: 0 (Monday) to 6 (Sunday). */
  weekdays: number[] | null;
  /** Monthly: 1 to 31, or -1 for the last day. */
  month_day: number | null;
  starts_on: string;
  ends_on: string | null;
  paused: boolean;
};

/** A task type (task_types.py as_dict). */
export type TTeamosTaskType = {
  id: string;
  name: string;
  description: string | null;
  default_department_id: string | null;
  default_department: string | null;
  default_priority: string;
  turnaround_days: number | null;
  fields: TTeamosTemplateField[];
  transitions: TTeamosTaskTypeTransition[];
  schedules: TTeamosTaskSchedule[];
  task_count: number;
  updated_at: string;
};

/** GET …/task-types/: the types, and what they may choose from. */
export type TTeamosTaskTypes = {
  can_edit: boolean;
  types: TTeamosTaskType[];
  options: {
    departments: { id: string; name: string }[];
    fields: TTeamosWorkspaceField[];
    priorities: string[];
    field_types: Record<TTeamosTemplateField["type"], string>;
    triggers: string[];
    frequencies: string[];
  };
};

/** What the task type editor sends. A number field sends what was typed when it is not a number, so the server
 * says what is wrong with it. */
export type TTeamosTaskTypeInput = {
  name: string;
  description: string | null;
  default_department_id: string | null;
  default_priority: string;
  turnaround_days: number | string | null;
  fields: TTeamosTemplateFieldInput[];
  transitions: { to_type_id: string; trigger: string; when_option_id: string | null }[];
  schedules: {
    id?: string;
    frequency: string;
    interval: number | string;
    weekdays: number[] | null;
    month_day: number | string | null;
    title: string | null;
    department_id: string | null;
    starts_on: string | null;
    ends_on: string | null;
    paused: boolean;
  }[];
};

/** An intake template (intake_templates.py as_dict). */
export type TTeamosIntakeTemplate = {
  id: string;
  name: string;
  description: string | null;
  title_pattern: string;
  fields: TTeamosTemplateField[];
  first_types: { id: string; name: string }[];
  updated_at: string;
};

/** GET …/intake-templates/. */
export type TTeamosIntakeTemplates = {
  can_edit: boolean;
  templates: TTeamosIntakeTemplate[];
  options: {
    fields: TTeamosWorkspaceField[];
    field_types: Record<TTeamosTemplateField["type"], string>;
    task_types: { id: string; name: string; has_department: boolean }[];
  };
};

export type TTeamosIntakeTemplateInput = {
  name: string;
  description: string | null;
  title_pattern: string;
  fields: TTeamosTemplateFieldInput[];
  first_type_ids: string[];
};

/** DELETE of a task type or an intake template: what to tell the person. */
export type TTeamosRetired = { retired: boolean; message: string };

/** A day of the working week, as the server stores it (workspace_settings.DAYS). */
export type TTeamosWeekDay = "mon" | "tue" | "wed" | "thu" | "fri" | "sat" | "sun";

/** The working days and hours (the setting `working_week`); times are "HH:MM", 24-hour. */
export type TTeamosWorkingWeek = { days: TTeamosWeekDay[]; start: string; end: string };

/** What a setting of the workspace holds. */
export type TTeamosWorkspaceSettingValue = string | number | TTeamosWorkingWeek;

/** A setting of the workspace (workspace_settings.py). */
export type TTeamosWorkspaceSetting = {
  key: string;
  value: TTeamosWorkspaceSettingValue;
  default: TTeamosWorkspaceSettingValue;
  /** int and text: typed; choice: one of `choices`, or "" for none; week: the days and the hours. */
  kind: "int" | "text" | "choice" | "week";
  label: string;
  help: string;
  min: number;
  max: number;
  /** Whether the reader may change it: one that only an admin changes is not, for anyone else. */
  editable: boolean;
  /** Set when only an admin of the workspace changes it: why. */
  admin_only: string | null;
  /** For a choice: what may be picked. */
  choices: { value: string; label: string }[];
};

/** GET …/settings/. */
export type TTeamosWorkspaceSettings = {
  settings: TTeamosWorkspaceSetting[];
  can_edit: boolean;
  terms: TTeamosTerms;
};

/** PATCH …/settings/: the settings, and the keys it saved. */
export type TTeamosWorkspaceSettingsSaved = TTeamosWorkspaceSettings & { changed: string[] };

/** Who sees a dashboard: only its owner, or ("workspace") the members of its project, and the instance admin
 * alone when it has no project (dashboards.py). */
export type TTeamosSharing = "private" | "workspace";

/** How a condition asks of a field (widget_fields.HOWS). */
export type TTeamosConditionHow =
  | "is"
  | "is_not"
  | "contains"
  | "past"
  | "not_past"
  | "within"
  | "beyond"
  | "any"
  | "none";

/** A condition a widget counts by: only the work items whose field (its key) is, is not or contains the value,
 * is a date before today, or within or beyond so many days from it (the value), or has one at all
 * (widget_fields.py). */
export type TTeamosWidgetCondition = { field: string; how: TTeamosConditionHow; value: string };

/** A field of the company's a dashboard's widgets may ask a condition of: a choice field's options, and what its
 * type may be asked. */
export type TTeamosWidgetField = {
  key: string;
  label: string;
  type: string;
  options: string[];
  hows: TTeamosConditionHow[];
};

/** What a kind counts by when it is a field of the company's: "field:" and the field's key. */
export type TTeamosByField = `field:${string}`;

/** The filters every widget that counts work items takes (widgets.py, clean_filters). Which projects it counts
 * is its dashboard's (TTeamosDashboard.project). */
export type TTeamosWidgetFilters = {
  state_groups: string[];
  priorities: string[];
  period: string;
  assignee: "anyone" | "me" | "nobody";
  overdue: boolean;
  /** Not there on a widget saved before the conditions were. */
  where?: TTeamosWidgetCondition[];
  /** Whether all of them must be met, or one is enough. */
  match?: "all" | "any";
};

/** A widget's settings: the filters, and the options of its kind (widgets.Option), by their key. */
export type TTeamosWidgetConfig = TTeamosWidgetFilters & Record<string, unknown>;

/** A widget of a dashboard, its settings and its place. */
export type TTeamosWidget = {
  id: string;
  kind: string;
  kind_label: string;
  title: string;
  config: TTeamosWidgetConfig;
  position: number;
  width: number;
  height: number;
  updated_at: string;
};

/** A dashboard's project: named to a viewer in it, hidden from anyone else (dashboards.py, project_dict). */
export type TTeamosDashboardProject =
  | { hidden?: false; id: string; name: string; identifier: string }
  | { hidden: true; id?: undefined; name?: undefined; identifier?: undefined };

/** A dashboard as the list gives it; GET of one adds its widgets. */
export type TTeamosDashboard = {
  id: string;
  name: string;
  description: string;
  sharing: TTeamosSharing;
  /** The one project its widgets count, picked when it is made; null: all the projects of whoever is looking. A
   * viewer not in that project is not told which it is (ADR 0010): { hidden: true }. */
  project: TTeamosDashboardProject | null;
  /** The two date and time fields its times run between; null: the time its work items spent in progress. */
  time: { start: string; end: string } | null;
  /** Whether its viewers are counted everyone's work items of its project, which an admin turns on (ADR 0047). */
  counts_everyone: boolean;
  /** The date and time fields of its project, for that choice; with the widgets only. */
  time_fields?: { key: string; label: string }[];
  owner: { id: string; name: string } | null;
  mine: boolean;
  can_edit: boolean;
  widget_count: number;
  created_at: string;
  updated_at: string;
  widgets?: TTeamosWidget[];
};

/** A value an option of a widget kind takes. */
export type TTeamosOptionValue = string | number | boolean;

/** An option of a widget kind, offered as its choices (a yes or no when they are true and false). */
export type TTeamosWidgetOption = {
  key: string;
  label: string;
  hint: string;
  default: TTeamosOptionValue;
  choices: { id: TTeamosOptionValue; label: string }[];
};

/** A kind of widget (widgets.KINDS): its name, what it shows, the size it starts at, whether it takes the work
 * item filters, and its own options. */
export type TTeamosWidgetKind = {
  kind: string;
  label: string;
  description: string;
  width: number;
  height: number;
  filters: boolean;
  options: TTeamosWidgetOption[];
  /** Its settings that are not one choice of a list, each with a form of its own (parts.tsx). */
  parts: TTeamosWidgetPart[];
  /** What it shows that its readers may name (a table's columns, a chart's lines), each shown only while the
   * option `when` names has that value. */
  figures: TTeamosWidgetFigure[];
};

/** widgets.PARTS: a Number's target, a checklist's rows and columns, a list's columns. */
export type TTeamosWidgetPart = "target" | "checklist" | "columns";

/** A figure a widget shows and its usual label (widgets.Figure); config.labels renames it. */
export type TTeamosWidgetFigure = { id: string; label: string; when: { key: string; value: unknown } | null };

/** What a figure is (widgets.MEASURES): how many work items, how many completed, or their time in progress, in
 * whole minutes. */
export type TTeamosMeasure = "items" | "completed" | "average_time" | "total_time";

/** A dashboard template (dashboard_templates.py) a new dashboard may start from. */
export type TTeamosDashboardTemplate = { id: string; name: string; description: string; widget_count: number };

/** What the dashboard and widget editors offer. */
export type TTeamosDashboardChoices = {
  kinds: TTeamosWidgetKind[];
  widths: number[];
  heights: number[];
  sharing: { id: TTeamosSharing; label: string }[];
  projects: { id: string; name: string; identifier: string }[];
  periods: { id: string; label: string }[];
  assignees: { id: string; label: string }[];
  state_groups: string[];
  priorities: string[];
  /** The fields a dashboard's widgets may ask conditions of: its project's, or with no project the workspace's;
   * then the state and the label ("plane:state", "plane:label"), with the names its project uses.
   * Empty on the list of dashboards. */
  fields: TTeamosWidgetField[];
  hows: { id: TTeamosConditionHow; label: string }[];
  matches: { id: "all" | "any"; label: string }[];
  /** What a checklist counts of a field besides its options. */
  marks: { id: string; label: string }[];
  /** What Plane keeps of a work item that a list may show in a column. */
  list_columns: { key: string; label: string }[];
  /** Whether the person looking may let a dashboard count everyone's work items. */
  may_count_everyone: boolean;
};

/** GET …/dashboards/. */
export type TTeamosDashboards = TTeamosDashboardChoices & {
  dashboards: TTeamosDashboard[];
  templates: TTeamosDashboardTemplate[];
  /** false for a member who only reads (ADR 0021): only an admin of the workspace adds dashboards. */
  can_add: boolean;
};

/** A row of a checklist: a choice field, and the date field beside it ("" for none), by their keys. */
export type TTeamosChecklistRow = { field: string; date: string };

/** A column of a checklist: its label, and the marks it counts (widget_checks.py): "none", "past", "d30", "d60",
 * "d90", or "is:" and an option. */
export type TTeamosChecklistColumn = { label: string; counts: string[] };

/** A column of a work item list, and the kind of thing it says: a field's type, or what Plane keeps. */
export type TTeamosListColumn = { id: string; label: string; type: string };

/** GET …/dashboards/<id>/. */
export type TTeamosDashboardDetail = TTeamosDashboardChoices & {
  dashboard: TTeamosDashboard;
  /** false for a member who only reads (ADR 0021): no "Make a copy". */
  can_add: boolean;
};

/** POST or PATCH of a dashboard. */
export type TTeamosDashboardInput = {
  name?: string;
  description?: string | null;
  sharing?: TTeamosSharing;
  /** A project the person is a member of; null: all the projects of whoever is looking. */
  project?: string | null;
  time?: { start: string; end: string } | null;
  counts_everyone?: boolean;
  layout?: { id: string; width: number; height: number }[];
  /** On POST only: start from this template, or as a copy of this dashboard. */
  template?: string;
  copy_of?: string;
};

/** POST or PATCH of a widget. */
export type TTeamosWidgetInput = {
  kind?: string;
  title?: string;
  config?: TTeamosWidgetConfig;
  width?: number;
  height?: number;
};

/** How far a module, or a person's part of it, is: of `total` work items, `completed` are done. */
export type TTeamosModuleShare = { name: string; total: number; completed: number; percent: number | null };

/** A count by state group, every group named. */
export type TTeamosGroupCounts = Record<"backlog" | "unstarted" | "started" | "completed" | "cancelled", number>;

/** A row of a Table widget: a project or an assignee (id null: the unassigned work items). */
export type TTeamosTableColumn =
  | "total"
  | "pending"
  | "started"
  | "completed"
  | "cancelled"
  | "overdue"
  | "average_time"
  | "total_time";
/** A row of a Table widget: the figures of its columns (by state, or the measures; a time in minutes, null with
 * nothing to average). */
export type TTeamosTableRow = {
  id: string | null;
  label: string;
  identifier?: string;
} & Partial<Record<TTeamosTableColumn, number | null>>;

/** A work item a Work item list widget shows. */
export type TTeamosListedItem = {
  id: string;
  key: string;
  name: string;
  project: { id: string; identifier: string };
  state: { name: string; group: string } | null;
  priority: string;
  assignees: string[];
  target_date: string | null;
  overdue: boolean;
  /** What the columns chosen say of it, by the column's id: a text, a day, a number of days, or the labels of what
   * is outstanding. Nothing for a field with no value. */
  values: Record<string, string | number | string[] | null | undefined>;
};

/** A setup file (setup_file.py): what a page exports, as JSON. The page keeps it as it is and sends it back. */
export type TTeamosSetupFile = { teamos_setup: number; exported_at: string } & Record<string, unknown>;

/** What an import did: how many of each kind it added, how many were there already, and what to know (what it
 * left out and why, what an admin still has to do). */
export type TTeamosSetupResult = {
  made: Record<string, number>;
  already: Record<string, number>;
  notes: string[];
};

/** GET …/widgets/<id>/items/: the work items behind one figure of a widget (a number, a bar, a point of a line),
 * a group a line of a line chart; up to 100 of each, the newest first. */
export type TTeamosWidgetItems = {
  groups: {
    id: string;
    label: string;
    total: number;
    more: number;
    work_items: {
      id: string;
      key: string;
      name: string;
      state: string | null;
      /** The group of its state (backlog, unstarted, started, completed, cancelled): the colour beside the state. */
      state_group: string | null;
      assignees: string[];
      created: string;
      completed: string | null;
    }[];
  }[];
};

/** GET …/dashboards/<id>/data/: the figures of several widgets by their ids, and why the others have none. */
export type TTeamosDashboardData = {
  data: Record<string, TTeamosWidgetData>;
  errors: Record<string, TTeamosErrorBody & { status: number }>;
};

/** GET …/widgets/<id>/data/: a widget's figures, counted for the person looking, by its kind. */
export type TTeamosWidgetData = {
  widget: string;
  hidden_projects: number;
  note: string | null;
} & (
  | {
      kind: "count";
      measure: TTeamosMeasure;
      value: number | null;
      before: number | null;
      compared: boolean;
      /** How many it is out of, if any. */
      target: number | null;
      /** Shown in red unless it is 0. */
      alert: boolean;
    }
  | {
      /** Bars drawn sideways: a bar a state (its id is the state's name), or a bar an assignee of the open work items. */
      kind: "bar_rows";
      show: "state" | "open_assignee" | TTeamosByField;
      /** The field's label, when the bars are a field's values. */
      by_label: string | null;
      /** group: the state's group, for its colour. id null: the work items nobody is assigned to, or those the
       * field has no value on. */
      bars: { id: string | null; label: string; total: number; group?: string }[];
      more: number;
      total: number;
      notes: string[];
    }
  | {
      /** sprint_carry: a bar a sprint, the work items carried over from it, split by assignee or not. */
      kind: "bar" | "sprint_carry";
      /** age: the work items in progress now, a bar for how long ago work on them started. sprint: a bar a sprint. */
      by: "state_group" | "priority" | "assignee" | "project" | "label" | "age" | "sprint" | TTeamosByField;
      /** The field's label, when the bars are a field's values. */
      by_label?: string | null;
      stack: boolean;
      /** The parts of a split bar: state groups, or for sprints the assignees ("others", "none" for nobody). */
      groups: { id: string; label: string }[];
      bars: {
        id: string | null;
        label: string;
        total: number;
        counts?: Record<string, number>;
        /** By age: the bar's work items, the longest in progress first (up to 100). By sprint: those carried
         * over, the last moved first, with the sprint each went to. */
        items?: {
          id: string;
          key: string;
          name: string;
          state: string | null;
          state_group: string | null;
          assignees: string[];
          since: string;
          to?: string | null;
        }[];
      }[];
      more: number;
      total: number;
      notes: string[];
    }
  | {
      /** sprint_flow: a point a sprint (its name, or "Sprint 1" when two quarters are compared). sprint_bars: a
       * point a sprint by name, and two series, what its first and its second bar show; `more` is how many older
       * sprints are left out. */
      kind: "line" | "sprint_flow" | "sprint_bars";
      unit: "day" | "week" | "month" | "sprint";
      /** Its values are times in minutes, not counts. */
      minutes: boolean;
      points: string[];
      series: { id: string; label: string; values: number[] }[];
      more: number;
    }
  | {
      kind: "sprints";
      mode: "period" | "quarters";
      /** One group for a stretch of days, two for two quarters; the sprints of each, the oldest first. */
      groups: {
        label: string;
        sprints: {
          id: string;
          name: string;
          start: string;
          end: string;
          running: boolean;
          total: number;
          closed: number;
          open: number;
          percent: number | null;
        }[];
        more: number;
        totals: {
          sprints: number;
          total: number;
          closed: number;
          open: number;
          percent: number | null;
          closed_per_sprint: number | null;
        };
      }[];
    }
  | {
      kind: "table";
      rows_by: "project" | "assignee" | TTeamosByField;
      /** The field's label, when the rows are a field's values. */
      rows_label: string | null;
      columns: { id: TTeamosTableColumn; label: string }[];
      rows: TTeamosTableRow[];
      totals: Partial<Record<TTeamosTableColumn, number | null>> | null;
      more: number;
      notes: string[];
    }
  | { kind: "list"; columns: TTeamosListColumn[]; items: TTeamosListedItem[]; total: number }
  | {
      kind: "checklist";
      columns: { id: string; label: string; tone: "danger" | "warning" | null }[];
      /** A row a field, a figure a column: null where the column asks of a date the field does not have. */
      rows: { id: string; label: string; cells: (number | null)[] }[];
      total: number;
      notes: string[];
    }
  | {
      kind: "people";
      /** The stretches of days, each with the team's mean time in progress (minutes). */
      periods: { days: number; label: string; team: number | null }[];
      /** A row a person: for each stretch their mean, of how many, and their mean in the stretch just before. */
      people: {
        id: string;
        name: string;
        periods: { days: number; mine: number | null; count: number; before: number | null }[];
      }[];
      more: number;
    }
  | {
      kind: "modules";
      /** A row a module, by name: its work items that are not cancelled, how many are completed, and the same for
       * each person they are assigned to (id null: those assigned to nobody). percent is null with none. */
      modules: (TTeamosModuleShare & { id: string; people: (TTeamosModuleShare & { id: string | null })[] })[];
      more: number;
      notes: string[];
    }
  | { kind: "goals"; goals: TTeamosGoal[]; statuses: Record<TTeamosGoalStatus, string> }
  | ({
      kind: "kpi_score";
      /** The total, or the mean of the totals of the people it is about; null while nobody has a score. */
      value: number | null;
      mark: TTeamosKpiMark | null;
      before: number | null;
      compared: boolean;
      /** How many people's scores the figure counts. */
      people: number;
    } & TTeamosKpiWidgetSaid)
  | ({
      kind: "goal_progress";
      /** Each company goal with the people working towards it, and how they did in the quarter. */
      goals: {
        id: string;
        name: string;
        status: TTeamosGoalStatus;
        target_date: string | null;
        departments: string[];
        goal_count: number;
        state: "on_track" | "at_risk" | "behind" | "no_marks";
        counts: Record<TTeamosKpiMark | "none", number>;
        people: {
          id: string;
          name: string;
          role: string;
          total: number | null;
          mark: TTeamosKpiMark | null;
          goals: {
            name: string;
            weight: number;
            how: string;
            figure: string | null;
            points: number | null;
            mark: TTeamosKpiMark | null;
          }[];
        }[];
        work_items: { linked: number; completed: number };
      }[];
      states: Record<"on_track" | "at_risk" | "behind" | "no_marks", string>;
      /** Everyone with goals whose marks the reader may read, with their total over all of them. */
      people: { id: string; name: string; role: string; total: number | null; mark: TTeamosKpiMark | null }[];
    } & TTeamosKpiWidgetSaid)
  | ({
      kind: "kpi_scorecard";
      rows: {
        kpi_id: string;
        name: string;
        target: string;
        group: string;
        goal: string;
        weight: number;
        how: string;
        points: number | null;
        mark: TTeamosKpiMark | null;
        weighted: number | null;
      }[];
      total: number | null;
      mark: TTeamosKpiMark | null;
      scored: number;
      /** The names of the people whose scores it shows (several: their mean). */
      of: string[];
    } & TTeamosKpiWidgetSaid)
  | ({
      kind: "kpi_people";
      rows: {
        id: string;
        name: string;
        role: string;
        total: number;
        mark: TTeamosKpiMark;
        groups: { name: string; value: number | null }[];
      }[];
      more: number;
    } & TTeamosKpiWidgetSaid)
  | {
      kind: "team";
      /** For each stretch of days: the viewer's mean time in progress (minutes) and the team's, and of how many. */
      rows: {
        days: number;
        label: string;
        mine: number | null;
        mine_count: number;
        team: number | null;
        team_count: number;
      }[];
    }
  | {
      kind: "leaderboard";
      order: "most" | "least";
      measure: TTeamosMeasure;
      people: { id: string; name: string; value: number }[];
      population: number;
    }
);

/** The page of the link in an invitation email, /invite/<token> (apps/api/plane/teamos/invite_links.py). */
export type TTeamosInviteLink = {
  email: string;
  /** The name the admin typed when inviting, which the account takes; null for an invitation sent without one. */
  name: { first_name: string; last_name: string } | null;
  /** "Admin", "Member" or "Guest". */
  access: string;
  /** The invitation also makes them a super user (an instance admin): ADR 0023. */
  instance_admin?: boolean;
  workspace: { name: string; slug: string };
  invited_by: string;
  expires_at: string;
  /** What its holder does next: set up an account, sign in to theirs, join, or switch from another account. */
  next: "set_up" | "sign_in" | "join" | "switch";
  signed_in_as: string | null;
  /** God mode's Passwords are on: a new account chooses one. */
  passwords: boolean;
};

export type TTeamosInviteJoined = { workspace: { name: string; slug: string }; redirect: string };

/** A run of the Linear import of a project's settings, or a preview of one (apps/api/plane/teamos/linear_runs.py). */
export type TTeamosLinearRun = {
  id: string;
  status: "queued" | "running" | "done" | "failed";
  /** A preview kept nothing: its result is what an import would do. */
  preview: boolean;
  overwrite: boolean;
  team: TTeamosLinearTeam;
  /** What a running one is doing, in words. */
  stage: string;
  result: {
    /** What Linear holds for the team: {issues: 95, cycles: 13, …}. */
    read: Record<string, number>;
    added: Record<string, number>;
    changed: Record<string, number>;
    notes: string[];
    more_notes: number;
  } | null;
  /** Why a failed one failed. */
  error: string | null;
  started_by: string | null;
  created_at: string;
  finished_at: string | null;
};

export type TTeamosLinearTeam = { id: string; key: string; name: string };

export type TTeamosLinearImport = {
  project: { id: string; name: string; identifier: string };
  /** The Linear team the project is tied to by its first import. */
  team: TTeamosLinearTeam | null;
  /** The project holds an import from somewhere else, so Linear's cannot come into it. */
  other_import: boolean;
  work_items: number;
  /** The run waiting or working. */
  active: TTeamosLinearRun | null;
  /** The runs that ended, newest first. */
  runs: TTeamosLinearRun[];
};

/** What starts a run. The key is sent, used and never read back. */
export type TTeamosLinearStart = { key: string; team_id: string; preview: boolean; overwrite: boolean };

/** The answer to untying a project from its Linear team: the team it was tied to, and what to say. */
export type TTeamosLinearUntied = { untied: TTeamosLinearTeam; message: string };

/** KPIs a line manager or an admin scores (kpis.py). A score is a percent: 100 meets the expectation, more exceeds it. */
/** How an individual goal went: 0, 1 or 2 points. */
export type TTeamosKpiMark = "not_met" | "met" | "exceeded";

/** What every KPI widget says besides its figures: the quarter in words, and how many people the reader may not read. */
export type TTeamosKpiWidgetSaid = {
  quarter: string;
  hidden_people: number;
  marks: Record<TTeamosKpiMark, string>;
};

/** A KPI on a role's form, with its group, the group's goal and its weight in percent. */
export type TTeamosKpiFormRow = {
  kpi_id: string;
  name: string;
  description: string;
  target: string;
  group: { id: string; name: string };
  goal: { id: string; name: string };
  /** What it counts for in this person's total; a person's weights total 100. */
  weight: number;
  /** As it was set on the role's form, or on the person's own goal; weight differs when they have goals of their own. */
  form_weight?: number;
  /** Marked from work items (true), or by hand. */
  measured: boolean;
  /** "By hand", or the measure in a line. */
  how: string;
  /** A goal of this person only, not of their role. */
  personal?: boolean;
};

export type TTeamosGoalStatus = "open" | "achieved" | "missed";
/** A company goal: department goals are under it and work items are linked to it (goals.py). */
export type TTeamosKpiGoal = {
  id: string;
  name: string;
  description: string;
  target_date: string | null;
  status: TTeamosGoalStatus;
};
export type TTeamosDepartmentName = { id: string; name: string };
/** A role involved in a goal: the role of people its work items are assigned to, or of whoever created them.
 * id null: people who are not in the org chart. */
export type TTeamosGoalRole = {
  id: string | null;
  name: string;
  department: string | null;
  people: number;
  names: string[];
  work_items: number;
  completed: number;
  assignee: boolean;
  creator: boolean;
};
/** A goal with how far it is, counted for the person looking: of its linked work items that are not cancelled,
 * how many are completed. hidden: linked work items they may not open. */
export type TTeamosGoal = TTeamosKpiGoal & {
  status_label: string;
  status_note: string;
  status_by: string | null;
  status_at: string | null;
  progress: { total: number; completed: number; percent: number | null; hidden: number };
  roles: TTeamosGoalRole[];
  /** The names of the department goals under it. */
  groups: string[];
};
/** GET …/goals/ */
export type TTeamosGoals = {
  can_edit: boolean;
  statuses: Record<TTeamosGoalStatus, string>;
  departments: TTeamosDepartmentName[];
  goals: TTeamosGoal[];
  /** This quarter, of the people whose marks the reader may read: who has each individual goal and their mark
   * (kpis, with how many have each mark), and under each company goal everyone with a goal there, once, with the
   * mark of their goals under it together, and what those add up to (goals). */
  marked: {
    quarter: string;
    marks: Record<TTeamosKpiMark, string>;
    states: Record<TTeamosGoalState, string>;
    kpis: Record<string, Record<TTeamosKpiMark, number> & { people: TTeamosMarkedPerson[]; state: TTeamosGoalState }>;
    goals: Record<string, { state: TTeamosGoalState; people: TTeamosMarkedPerson[] }>;
  };
};
/** A person on the Goals tab: their mark of a goal, or of their goals under a company goal; null until marked. */
export type TTeamosMarkedPerson = { id: string; name: string; mark: TTeamosKpiMark | null };
/** How a company goal is going, from the marks of its people. */
export type TTeamosGoalState = "on_track" | "at_risk" | "behind" | "no_marks";
/** GET …/goals/<id>/ */
export type TTeamosGoalDetail = {
  can_edit: boolean;
  statuses: Record<TTeamosGoalStatus, string>;
  departments: TTeamosDepartmentName[];
  goal: TTeamosGoal;
  work_items: {
    id: string;
    project_id: string;
    key: string;
    name: string;
    state: string;
    group: string;
    assignees: string[];
  }[];
  more: number;
};
/** GET, PUT …/work-items/<id>/goal/: the goal a work item is linked to, and the open goals to choose from. */
export type TTeamosWorkItemGoal = {
  goal: { id: string; name: string; status: TTeamosGoalStatus } | null;
  goals: { id: string; name: string }[];
  can_edit: boolean;
};
/** A department goal, under a company goal. department_ids: the departments it is for; none: every department's. */
export type TTeamosKpiGroup = { id: string; name: string; goal_id: string; department_ids: string[] };
/** One condition of a measure: a state group, a label or a field of the project is, or contains, a value. */
export type TTeamosKpiCondition = { on: string; how: "is" | "contains"; value: string };
export type TTeamosKpiFigure = "count" | "completed" | "on_time" | "matching" | "average" | "hours" | "minutes";
/** How an individual goal is marked from the work items of a project (kpi_measures.py). */
export type TTeamosKpiMeasure = {
  /** "assignee", or "field:<key>" of a field that names the person. */
  who: string;
  where: TTeamosKpiCondition[];
  /** "due", "completed", "created" or "field:<key>" of a date field. */
  dated: string;
  figure: TTeamosKpiFigure;
  direction: "at_least" | "at_most";
  met: number;
  exceeded: number | null;
  match?: TTeamosKpiCondition;
  field?: string;
  start?: string;
  end?: string;
};
/** GET …/kpis/measure-fields/?project=: the projects, and with a project its fields, labels and the words. */
export type TTeamosKpiMeasureFields = {
  projects: { id: string; name: string }[];
  fields?: { key: string; label: string; type: string; options: string[] }[];
  labels?: string[];
  modules?: string[];
  state_groups?: Record<string, string>;
  figures?: Record<TTeamosKpiFigure, string>;
  dates?: Record<string, string>;
  directions?: Record<string, string>;
};
/** POST …/kpis/measure-preview/: what a measure counts in a quarter. */
export type TTeamosKpiMeasurePreview = {
  label: string;
  counted: number;
  unmatched: number;
  rows: { id: string; full_name: string; figure: string; mark: TTeamosKpiMark | null }[];
  marks: Record<TTeamosKpiMark, string>;
};
/** GET …/kpis/people/<id>/work-items/?kpi=: the work items behind a mark. counts: null when it is left out of the
 * figure (not due yet), or every one counts alike. */
export type TTeamosKpiWorkItems = {
  project: { id: string; name: string };
  work_items: {
    id: string;
    key: string;
    name: string;
    state: string;
    due: string | null;
    completed: string | null;
    counts: boolean | null;
    /** Why it counts or does not, in words; "" where every work item counts alike. */
    why: string;
  }[];
  more: number;
};
export type TTeamosKpi = {
  id: string;
  name: string;
  description: string;
  target: string;
  group_id: string;
  /** The company goal it is under. */
  goal_id: string;
  /** The role it is a goal of: a goal is one role's, never shared. null: an older goal that has no role yet. */
  role_id: string | null;
  /** Whose alone it is, with the role they hold today; null: a goal of a role. */
  person: { id: string; full_name: string; role_id: string } | null;
  /** The weight of a person's own goal, in percent; a role's goal has its weight on the role's form. */
  weight: number | null;
  /** The departments of its department goal; none: every department's. */
  department_ids: string[];
  /** null: marked by hand. */
  measure: TTeamosKpiMeasure | null;
  project: { id: string; name: string } | null;
  how: string;
  /** How many roles have it on their form. */
  roles: number;
};
export type TTeamosKpiRole = {
  id: string;
  name: string;
  department: string | null;
  department_id: string | null;
  holders: string[];
  can_edit: boolean;
  form: TTeamosKpiFormRow[];
  /** Its goals that were archived, which may be restored. */
  archived: { id: string; name: string; goal_id: string; person: string | null }[];
  total_weight: number;
};
export type TTeamosKpiPerson = {
  id: string;
  full_name: string;
  role_id: string;
  role_name: string;
  can_score: boolean;
  is_me: boolean;
};

/** GET …/kpis/: everything the KPIs page shows, and what the person looking may change. */
export type TTeamosKpiLibrary = {
  /** Whether the reader changes the goals of roles and people of the quarter shown; false once it has ended. */
  can_edit: boolean;
  /** Whether the reader changes company goals, which are not of a quarter. */
  can_edit_goals: boolean;
  /** The instance admin and an admin of the workspace: everyone's goals, forms and marks are here. Anyone else has
   * their own (a line manager those of the people under them too), and no Role forms tab. */
  sees_everyone: boolean;
  me: string | null;
  goals: TTeamosKpiGoal[];
  departments: TTeamosDepartmentName[];
  groups: TTeamosKpiGroup[];
  kpis: TTeamosKpi[];
  roles: TTeamosKpiRole[];
  /** The people whose scores the person looking may read. */
  people: TTeamosKpiPerson[];
  /** The quarter whose goals, forms and archived goals this is; copy_from: the latest earlier quarter with
   * goals, which the reader may copy into it (null: none, or it is not theirs to change). */
  quarter: TTeamosKpiQuarter & { copy_from: TTeamosKpiQuarter | null };
  /** The quarter today is in. */
  today: { year: number; quarter: number; label: string };
  /** The quarters to choose from, the latest first: the next one, today's and those before. */
  quarters: TTeamosKpiQuarter[];
  marks: Record<TTeamosKpiMark, string>;
  /** After a copy: what was copied, in words. */
  done?: string;
};

/** A quarter and how many goals of roles and people it has. when: it has ended, it is today's, or it is ahead. */
export type TTeamosKpiQuarter = {
  year: number;
  quarter: number;
  label: string;
  goals: number;
  when: "past" | "now" | "ahead";
};

/** GET …/kpis/people/<id>/scores/: a person's form with their scores of one quarter. */
export type TTeamosKpiScorecard = {
  person: { id: string; full_name: string };
  role: { id: string; name: string };
  year: number;
  quarter: number;
  label: string;
  rows: (TTeamosKpiFormRow & {
    mark: TTeamosKpiMark | null;
    /** 0, 1 or 2. */
    points: number | null;
    /** What the work items say ("18 of 20 · 90%"), for a measured goal. */
    figure: string | null;
    weighted: number | null;
    note: string;
    scored_by: string | null;
    scored_at: string | null;
  })[];
  /** The scores weighted, over the KPIs scored so far; null while none is. */
  total: number | null;
  mark: TTeamosKpiMark | null;
  scored: number;
  of: number;
  can_score: boolean;
  marks: Record<TTeamosKpiMark, string>;
};
