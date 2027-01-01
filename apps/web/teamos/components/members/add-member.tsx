/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { useEffect, useState } from "react";
import type { FormEvent, KeyboardEvent, ReactNode } from "react";
import { observer } from "mobx-react";
import { useParams } from "next/navigation";
import { Button } from "@makeplane/propel/components/button";
import { CheckboxField } from "@makeplane/propel/components/checkbox-field";
import {
  Dialog,
  DialogActions,
  DialogBody,
  DialogContent,
  DialogHeader,
  DialogHeading,
  DialogMain,
  DialogTitle,
} from "@makeplane/propel/components/dialog";
import { InputField } from "@makeplane/propel/components/input-field";
import { SelectField } from "@makeplane/propel/components/select-field";
import { TextButton } from "@makeplane/propel/components/text-button";
import { setToast } from "@plane/blocks/toast";
import { SendWorkspaceInvitationModal } from "@/components/workspace/members";
import type { TSendWorkspaceInvitationModalProps } from "@/components/workspace/members/invite-modal";
import { useMember } from "@/hooks/store/use-member";
import { useTeamosAdminRules, useTeamosIsSuperAdmin } from "@/teamos/components/members/instance-admin";
import { EUserPermissions } from "@plane/constants";
import { useTeamosPeople, useTeamosStructure } from "@/teamos/hooks/use-teamos";
import { toTeamosError } from "@/teamos/services/api.service";
import type { TTeamosStructure } from "@/teamos/types";

/** "Reports to": as the role map says, unless the person has their own reporting role. */
const MAP = "map";
/** The option that opens a creator in a select, beside the rows that exist. */
const NEW = "__new__";
/** "No one", as a select's value. */
const NONE = "__none__";
/** What they may do in the workspace: Plane's roles, as its invite form names them. */
const ACCESS = [
  { value: "15", label: "Member" },
  { value: "20", label: "Admin" },
  { value: "5", label: "Guest" },
];
/** Plane's Admin, as a select's value: the only access a super user is invited with (ADR 0023). */
const ADMIN = "20";

const SUPER_USER_HINT =
  "They also become an instance admin, with God mode, as you are. Only the super admin can send this invitation.";

const message = (failure: unknown) => toTeamosError(failure).message;

type TForm = {
  email: string;
  name: string;
  access: string;
  departmentId: string | null;
  roleId: string | null;
  reportsTo: string;
  startDate: string;
  /** A super user (an instance admin): the super admin's choice, for someone invited as Admin (ADR 0023). */
  superUser: boolean;
};

/** What is being added to the structure from the dialog, if anything. */
type TAdding = "department" | "role" | "manager" | null;

const blank = (): TForm => ({
  email: "",
  name: "",
  access: ACCESS[0].value,
  departmentId: null,
  roleId: null,
  reportsTo: MAP,
  startDate: "",
  superUser: false,
});

/**
 * "Add member" in Plane's Members settings: invite one person or several, and place each in the org chart in
 * the same save (department, role, who they report to, start date); all or none (people/invite/): "Send invitation" sends Plane's invitation and places them, with a department, level or role that is not there yet
 * added from the dialog. Plane's own invite, for several people at once without a place in the chart, stays one
 * click away. A workspace admin places them from the roles there are, with who they report to (ADR 0020): only the
 * instance admin adds departments or roles, or gives a start date. Anyone else gets
 * Plane's invite as it was.
 */
export const TeamosAddMember = observer(function TeamosAddMember(props: TSendWorkspaceInvitationModalProps) {
  const { isOpen, onClose } = props;
  const { workspaceSlug } = useParams();
  const slug = workspaceSlug?.toString() ?? "";
  const { getStructure, getError, fetchStructure } = useTeamosStructure();
  const [plane, setPlane] = useState(false);

  useEffect(() => {
    if (isOpen && slug) void fetchStructure(slug).catch(() => undefined);
  }, [isOpen, slug, fetchStructure]);

  const structure = getStructure(slug);
  const close = () => {
    setPlane(false);
    onClose();
  };
  if (plane || getError(slug) || (structure && !structure.can_edit && !structure.can_assign)) {
    return <SendWorkspaceInvitationModal {...props} onClose={close} />;
  }
  return (
    <Dialog
      open={isOpen}
      disablePointerDismissal
      onOpenChange={(open) => {
        if (!open) close();
      }}
    >
      <DialogContent size="md">
        {structure ? (
          <AddMemberForm slug={slug} structure={structure} onClose={close} onPlane={() => setPlane(true)} />
        ) : (
          <DialogMain>
            <DialogBody>
              <p className="text-body-sm-regular text-secondary">Loading…</p>
            </DialogBody>
          </DialogMain>
        )}
      </DialogContent>
    </Dialog>
  );
});

function AddMemberForm({
  slug,
  structure,
  onClose,
  onPlane,
}: {
  slug: string;
  structure: TTeamosStructure;
  onClose: () => void;
  onPlane: () => void;
}) {
  const { invite } = useTeamosPeople();
  const {
    workspace: { fetchWorkspaceMemberInvitations },
  } = useMember();
  const [forms, setForms] = useState<TForm[]>(() => [blank()]);
  // What is being added to the structure, and from which person's card.
  const [adding, setAdding] = useState<{ row: number; kind: TAdding } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  // A workspace admin gives a role and nothing else of the chart.
  const editor = structure.can_edit;
  const set = (row: number, part: Partial<TForm>) => {
    setForms((now) => now.map((form, index) => (index === row ? { ...form, ...part } : form)));
  };
  /** A creator's "Add": choose what it added, and close it. */
  const added = (row: number, part: Partial<TForm>) => {
    set(row, part);
    setAdding(null);
  };
  const isSuperAdmin = useTeamosIsSuperAdmin(slug);
  // Only an instance admin invites someone as Admin (invitations.py): anyone else is not offered it.
  const { canMakeAdmin } = useTeamosAdminRules(slug, EUserPermissions.MEMBER);
  const remove = (row: number) => {
    setForms((now) => now.filter((_, index) => index !== row));
    setAdding(null);
  };

  const body = (form: TForm) => ({
    email: form.email.trim(),
    invite_role: Number(form.access),
    full_name: form.name.trim(),
    role_id: form.roleId,
    reports_to_role_id: form.reportsTo === MAP ? null : form.reportsTo,
    ...(form.startDate && editor ? { start_date: form.startDate } : {}),
    ...(form.superUser && form.access === ADMIN ? { instance_admin: true } : {}),
  });

  const check = () => {
    if (adding) throw new Error("Add the new department or role first, or cancel it.");
    forms.forEach((form, index) => {
      const who = forms.length > 1 ? `Person ${index + 1}: ` : "";
      if (!form.email.trim()) throw new Error(`${who}type the email to send the invitation to.`);
      if (!form.name.trim()) throw new Error(`${who}type their name, as the org chart shows it.`);
      if (!form.departmentId) throw new Error(`${who}choose their department.`);
      if (!form.roleId) throw new Error(`${who}choose their role.`);
    });
  };

  const submit = (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    void (async () => {
      try {
        check();
        await invite(slug, forms.map(body));
        void fetchWorkspaceMemberInvitations(slug).catch(() => undefined);
        setToast({
          type: "success",
          title: forms.length === 1 ? `Invited ${forms[0].email.trim()}` : `Invited ${forms.length} people`,
          message:
            forms.length === 1
              ? `${forms[0].name.trim()} is in the org chart once they join.`
              : "Each is in the org chart once they join.",
        });
        onClose();
      } catch (failure) {
        setError(message(failure));
      } finally {
        setBusy(false);
      }
    })();
  };

  return (
    <form onSubmit={submit} className="flex min-h-0 flex-1 flex-col">
      <DialogMain>
        <DialogHeader>
          <DialogHeading>
            <DialogTitle>{forms.length === 1 ? "Add a member" : `Add ${forms.length} members`}</DialogTitle>
          </DialogHeading>
        </DialogHeader>
        <DialogBody tabIndex={0}>
          <div className="flex flex-col gap-4">
            {forms.map((form, row) => (
              <PersonFields
                // The rows have no id of their own; a removed row shifts the rest, and each keeps its values.
                // oxlint-disable-next-line react/no-array-index-key
                key={row}
                slug={slug}
                structure={structure}
                editor={editor}
                superAdmin={isSuperAdmin}
                canMakeAdmin={canMakeAdmin}
                form={form}
                number={forms.length > 1 ? row + 1 : null}
                adding={adding?.row === row ? adding.kind : null}
                onAdding={(kind) => setAdding(kind ? { row, kind } : null)}
                onChange={(part) => set(row, part)}
                onAdded={(part) => added(row, part)}
                onRemove={forms.length > 1 ? () => remove(row) : null}
              />
            ))}
            <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
              <TextButton
                variant="primary"
                size="md"
                onClick={() => setForms((now) => [...now, { ...blank(), access: now[now.length - 1].access }])}
                label="+ Add another person"
              />
              <TextButton
                variant="secondary"
                size="md"
                onClick={onPlane}
                label="Invite without placing them in the chart"
              />
            </div>
            {error && (
              <p role="alert" className="text-body-sm-regular text-danger-primary">
                {error}
              </p>
            )}
          </div>
        </DialogBody>
      </DialogMain>
      <DialogActions>
        <Button variant="secondary" size="md" stretch="auto" onClick={onClose} label="Cancel" />
        <Button
          variant="primary"
          size="md"
          stretch="auto"
          type="submit"
          loading={busy}
          label={forms.length === 1 ? "Send invitation" : `Send ${forms.length} invitations`}
        />
      </DialogActions>
    </form>
  );
}

/** One person's card: what each part of it is given, and how it reports back. */
type TPersonFieldsProps = {
  slug: string;
  structure: TTeamosStructure;
  editor: boolean;
  /** The signed-in user is the super admin, who alone invites a super user (ADR 0023). */
  superAdmin: boolean;
  /** The signed-in user is an instance admin, who alone invites someone as Admin. */
  canMakeAdmin: boolean;
  form: TForm;
  /** Person 1, 2, …: shown when there are several. */
  number: number | null;
  adding: TAdding;
  onAdding: (kind: TAdding) => void;
  onChange: (part: Partial<TForm>) => void;
  onAdded: (part: Partial<TForm>) => void;
  onRemove: (() => void) | null;
};

/** One person to invite: who, what they may do in Plane, and their place in the chart. */
function PersonFields({ number, onRemove, ...props }: TPersonFieldsProps) {
  return (
    <fieldset className={number ? "flex flex-col gap-4 rounded-md border border-subtle p-4" : "flex flex-col gap-4"}>
      {number && (
        <legend className="flex w-full items-center justify-between gap-2 px-1">
          <span className="text-body-sm-medium text-primary">Person {number}</span>
          {onRemove && <TextButton variant="secondary" size="md" onClick={onRemove} label="Remove" />}
        </legend>
      )}
      <WhoFields form={props.form} onChange={props.onChange} />
      <AccessFields
        superAdmin={props.superAdmin}
        canMakeAdmin={props.canMakeAdmin}
        form={props.form}
        onChange={props.onChange}
      />
      <PlaceFields {...props} />
      <ReportsToFields {...props} />
    </fieldset>
  );
}

/** Their email and their name. */
function WhoFields({ form, onChange }: Pick<TPersonFieldsProps, "form" | "onChange">) {
  return (
    <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
      <InputField
        size="lg"
        orientation="vertical"
        name="email"
        type="email"
        label="Email"
        description="The invitation goes to this address. They join with it."
        required
        value={form.email}
        onChange={(event) => onChange({ email: event.target.value })}
      />
      <InputField
        size="lg"
        orientation="vertical"
        name="full_name"
        label="Name"
        description="As the org chart shows it."
        required
        value={form.name}
        onChange={(event) => onChange({ name: event.target.value })}
      />
    </div>
  );
}

/** What they may do in Plane, and (for the super admin to choose) whether they are a super user. */
function AccessFields({
  superAdmin,
  canMakeAdmin,
  form,
  onChange,
}: Pick<TPersonFieldsProps, "superAdmin" | "canMakeAdmin" | "form" | "onChange">) {
  const options = canMakeAdmin ? ACCESS : ACCESS.filter((option) => option.value !== ADMIN);
  return (
    <>
      <SelectField<string>
        label="Workspace access"
        hint="What they may do in Plane."
        size="md"
        value={form.access}
        onValueChange={(value) => {
          const access = value ?? ACCESS[0].value;
          // Not invited as Admin any more: not a super user either.
          onChange(access === ADMIN ? { access } : { access, superUser: false });
        }}
        options={options}
      />
      {superAdmin && form.access === ADMIN && (
        <div title={SUPER_USER_HINT}>
          <CheckboxField
            size="md"
            label="Super user (instance admin)"
            checked={form.superUser}
            onCheckedChange={(checked) => onChange({ superUser: checked === true })}
          />
        </div>
      )}
    </>
  );
}

/** Their department and role, each with a creator for one that is not there yet. */
function PlaceFields({
  slug,
  structure,
  editor,
  form,
  adding,
  onAdding,
  onChange,
  onAdded,
}: Omit<TPersonFieldsProps, "superAdmin" | "canMakeAdmin" | "number" | "onRemove">) {
  const roles = structure.roles.filter((r) => r.department_id === form.departmentId && r.is_active);
  const levelName = (levelId: string) => structure.levels.find((l) => l.id === levelId)?.name ?? "";
  return (
    <>
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
        <SelectField<string>
          label="Department"
          size="md"
          placeholder={structure.departments.length ? "Choose a department" : "No departments yet: add one"}
          value={adding === "department" ? NEW : form.departmentId}
          onValueChange={(value) => {
            if (value === NEW) return onAdding("department");
            onAdding(null);
            onChange({ departmentId: value, roleId: null, reportsTo: MAP });
          }}
          options={[
            ...structure.departments.map((d) => ({ value: d.id, label: d.path.join(" › ") })),
            ...(editor ? [{ value: NEW, label: "+ New department…" }] : []),
          ]}
        />
        <SelectField<string>
          label="Role"
          size="md"
          placeholder={form.departmentId ? "Choose a role" : "Choose the department first"}
          disabled={!form.departmentId || adding === "department"}
          value={adding === "role" ? NEW : form.roleId}
          onValueChange={(value) => {
            if (value === NEW) return onAdding("role");
            onAdding(null);
            onChange({ roleId: value, reportsTo: MAP });
          }}
          options={[
            ...roles.map((r) => ({ value: r.id, label: `${r.name} · ${levelName(r.level_id)}` })),
            ...(editor ? [{ value: NEW, label: "+ New role in this department…" }] : []),
          ]}
        />
      </div>
      {adding === "department" && (
        <NewDepartment
          slug={slug}
          onAdded={(id) => onAdded({ departmentId: id, roleId: null, reportsTo: MAP })}
          onCancel={() => onAdding(null)}
        />
      )}
      {adding === "role" && form.departmentId && (
        <NewRole
          title="New role"
          slug={slug}
          structure={structure}
          departmentId={form.departmentId}
          aboveRank={null}
          onAdded={(id) => onAdded({ roleId: id, reportsTo: MAP })}
          onCancel={() => onAdding(null)}
        />
      )}
    </>
  );
}

/** Whom they report to (with a creator for a role that is not there yet), and the instance admin's start date. */
function ReportsToFields({
  slug,
  structure,
  editor,
  form,
  adding,
  onAdding,
  onChange,
  onAdded,
}: Omit<TPersonFieldsProps, "superAdmin" | "canMakeAdmin" | "number" | "onRemove">) {
  const rank = (levelId: string) => structure.levels.find((l) => l.id === levelId)?.rank ?? 0;
  const departmentName = (id: string) => structure.departments.find((d) => d.id === id)?.name ?? "";
  const role = structure.roles.find((r) => r.id === form.roleId);
  const roleMapsTo = structure.roles.find((r) => r.id === role?.reports_to_role_id);
  // Nobody new reports to a deactivated role.
  const above = role ? structure.roles.filter((r) => rank(r.level_id) < rank(role.level_id) && r.is_active) : [];
  const reportsTo = above.some((r) => r.id === form.reportsTo) ? form.reportsTo : MAP;
  return (
    <>
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
        <SelectField<string>
          label="Reports to"
          hint="Only roles on a higher level. Leave it to the role map unless this person is the exception."
          size="md"
          disabled={!role || adding === "role"}
          value={adding === "manager" ? NEW : reportsTo}
          onValueChange={(value) => {
            if (value === NEW) return onAdding("manager");
            onAdding(null);
            onChange({ reportsTo: value ?? MAP });
          }}
          options={[
            {
              value: MAP,
              label: roleMapsTo ? `As the role map: ${roleMapsTo.name}` : "As the role map: no one",
            },
            ...above.map((r) => ({ value: r.id, label: `${r.name} · ${departmentName(r.department_id)}` })),
            ...(editor ? [{ value: NEW, label: "+ New role to report to…" }] : []),
          ]}
        />
        {editor && (
          <InputField
            size="lg"
            orientation="vertical"
            name="start_date"
            type="date"
            label="Start date"
            description="The day they join the org chart. Left empty, today."
            value={form.startDate}
            onChange={(event) => onChange({ startDate: event.target.value })}
          />
        )}
      </div>
      {adding === "manager" && role && (
        <NewRole
          title="New role to report to"
          slug={slug}
          structure={structure}
          departmentId={null}
          aboveRank={rank(role.level_id)}
          onAdded={(id) => onAdded({ reportsTo: id })}
          onCancel={() => onAdding(null)}
        />
      )}
    </>
  );
}

/**
 * A small form inside the dialog's form. It is not a <form> of its own (forms do not nest): Enter in its fields
 * adds, instead of sending the invitation.
 */
function Panel({
  title,
  children,
  error,
  busy,
  addLabel,
  onAdd,
  onCancel,
}: {
  title: string;
  children: ReactNode;
  error: string | null;
  busy: boolean;
  addLabel: string;
  onAdd: () => void;
  onCancel: () => void;
}) {
  const enter = (event: KeyboardEvent<HTMLDivElement>) => {
    if (event.key === "Enter" && event.target instanceof HTMLInputElement) {
      event.preventDefault();
      onAdd();
    }
  };
  return (
    // oxlint-disable-next-line jsx-a11y/no-static-element-interactions -- only catches Enter from its own fields
    <div onKeyDown={enter} className="flex flex-col gap-3 rounded-md border border-subtle bg-layer-1 p-4">
      <p className="text-body-sm-medium text-primary">{title}</p>
      {children}
      {error && (
        <p role="alert" className="text-body-sm-regular text-danger-primary">
          {error}
        </p>
      )}
      <div className="flex gap-2">
        <Button variant="primary" size="sm" stretch="auto" loading={busy} onClick={onAdd} label={addLabel} />
        <Button variant="secondary" size="sm" stretch="auto" onClick={onCancel} label="Cancel" />
      </div>
    </div>
  );
}

type TCreator = {
  slug: string;
  onAdded: (id: string) => void;
  onCancel: () => void;
};

/** Adds a department to the structure (the Structure page's own add), then chooses it. */
function NewDepartment({ slug, onAdded, onCancel }: TCreator) {
  const { change } = useTeamosStructure();
  const [name, setName] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const add = () => {
    if (busy) return;
    if (!name.trim()) return setError("Type a name for the department.");
    setBusy(true);
    setError(null);
    void (async () => {
      try {
        const answer = await change(slug, "post", "departments/", { name: name.trim() });
        if (answer.id) onAdded(answer.id);
      } catch (failure) {
        setError(message(failure));
      } finally {
        setBusy(false);
      }
    })();
  };

  return (
    <Panel title="New department" error={error} busy={busy} addLabel="Add department" onAdd={add} onCancel={onCancel}>
      <InputField
        size="lg"
        orientation="vertical"
        name="new_department"
        label="Name"
        description="Added to the workspace's structure, as in TeamOS › Structure."
        value={name}
        onChange={(event) => setName(event.target.value)}
      />
    </Panel>
  );
}

/**
 * Adds a role (and its level, when that is new too), then chooses it. With a department given it is added there;
 * otherwise one is chosen. With `aboveRank` (a manager for someone on that level) only higher levels are offered,
 * and a new level goes just above it.
 */
function NewRole({
  slug,
  structure,
  onAdded,
  onCancel,
  departmentId: fixedDepartment,
  aboveRank,
  title,
}: TCreator & {
  structure: TTeamosStructure;
  departmentId: string | null;
  aboveRank: number | null;
  title: string;
}) {
  const { change } = useTeamosStructure();
  // The structure answers its levels top first.
  const allLevels = structure.levels;
  const levels = aboveRank === null ? allLevels : allLevels.filter((l) => l.rank < aboveRank);
  const [name, setName] = useState("");
  const [departmentId, setDepartmentId] = useState<string | null>(fixedDepartment);
  const [levelId, setLevelId] = useState<string | null>(levels.length ? null : NEW);
  const [levelName, setLevelName] = useState("");
  const [reportsTo, setReportsTo] = useState(NONE);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const department = structure.departments.find((d) => d.id === departmentId);
  const rankOf = (id: string) => structure.levels.find((l) => l.id === id)?.rank;
  // Where the role's level is (or will be, once added): it reports to a role above that.
  const rank = levelId === NEW ? (aboveRank ?? allLevels.length + 1) : levelId ? rankOf(levelId) : undefined;
  const above = rank === undefined ? [] : structure.roles.filter((r) => (rankOf(r.level_id) ?? rank) < rank);
  const departmentName = (id: string) => structure.departments.find((d) => d.id === id)?.name ?? "";

  const add = () => {
    if (busy) return;
    if (!name.trim()) return setError("Type a name for the role.");
    if (!departmentId) return setError("Choose the role's department.");
    if (!levelId) return setError("Choose the role's level.");
    if (levelId === NEW && !levelName.trim()) return setError("Type a name for the new level.");
    setBusy(true);
    setError(null);
    void (async () => {
      try {
        let level = levelId;
        if (level === NEW) {
          const made = await change(slug, "post", "levels/", {
            name: levelName.trim(),
            ...(aboveRank === null ? {} : { position: aboveRank }),
          });
          if (!made.id) throw new Error("The level was not added.");
          level = made.id;
          // The level stays even if the role is refused: choose it, so another try does not add it twice.
          setLevelId(level);
        }
        const answer = await change(slug, "post", "roles/", {
          name: name.trim(),
          department_id: departmentId,
          level_id: level,
          reports_to_role_id: above.some((r) => r.id === reportsTo) ? reportsTo : null,
        });
        if (answer.id) onAdded(answer.id);
      } catch (failure) {
        setError(message(failure));
      } finally {
        setBusy(false);
      }
    })();
  };

  return (
    <Panel title={title} error={error} busy={busy} addLabel="Add role" onAdd={add} onCancel={onCancel}>
      <InputField
        size="lg"
        orientation="vertical"
        name="new_role"
        label="Name"
        description={
          fixedDepartment && department
            ? `Added to ${department.path.join(" › ")}, as in TeamOS › Structure.`
            : "Added to the workspace's structure, as in TeamOS › Structure."
        }
        value={name}
        onChange={(event) => setName(event.target.value)}
      />
      {!fixedDepartment && (
        <SelectField<string>
          label="Department"
          size="md"
          placeholder={structure.departments.length ? "Choose a department" : "Add a department first"}
          disabled={!structure.departments.length}
          value={departmentId}
          onValueChange={(value) => setDepartmentId(value)}
          options={structure.departments.map((d) => ({ value: d.id, label: d.path.join(" › ") }))}
        />
      )}
      <SelectField<string>
        label="Level"
        hint={aboveRank === null ? "A new level goes at the bottom." : "Only levels above the person's role."}
        size="md"
        placeholder="Choose a level"
        value={levelId}
        onValueChange={(value) => {
          setLevelId(value);
          setReportsTo(NONE);
        }}
        options={[
          ...levels.map((l) => ({ value: l.id, label: l.name })),
          { value: NEW, label: aboveRank === null ? "+ New level…" : "+ New level, just above theirs…" },
        ]}
      />
      {levelId === NEW && (
        <InputField
          size="lg"
          orientation="vertical"
          name="new_level"
          label="New level's name"
          value={levelName}
          onChange={(event) => setLevelName(event.target.value)}
        />
      )}
      <SelectField<string>
        label="This role reports to"
        hint="The role map: who holders of this role report to. Only roles on a higher level."
        size="md"
        disabled={!levelId}
        value={reportsTo}
        onValueChange={(value) => setReportsTo(value ?? NONE)}
        options={[
          { value: NONE, label: "No one" },
          ...above.map((r) => ({ value: r.id, label: `${r.name} · ${departmentName(r.department_id)}` })),
        ]}
      />
    </Panel>
  );
}
