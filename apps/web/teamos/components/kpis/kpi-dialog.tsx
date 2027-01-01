/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { useEffect, useState } from "react";
import { InputField } from "@makeplane/propel/components/input-field";
import { SelectField } from "@makeplane/propel/components/select-field";
import { StructureDialog } from "@/teamos/components/structure/common";
import { kpisService } from "@/teamos/services/kpis.service";
import type { TTeamosKpi, TTeamosKpiLibrary } from "@/teamos/types";
import { BY_HAND, MeasureBuilder, draftOf, measureOf } from "./measure";
import type { TMeasureDraft } from "./measure";

const NEW_KPI = { name: "", target: "", description: "", weight: "" };

/** What the dialog is open on: an individual goal to change, or a new one, for a role and under a company goal
 * that are given (roleId, goalId) or chosen in the dialog. */
export type TKpiDialog = { kpi?: TTeamosKpi; goalId?: string; roleId?: string; personId?: string } | null;

/** What the dialog is titled: the goal being changed, else whose goal is added. */
function titleOf(editing: TTeamosKpi | undefined, person?: string, role?: string, goal?: string) {
  if (editing) return `Edit the goal "${editing.name}"`;
  if (person) return `Add a goal for ${person} only`;
  if (role) return `Add a goal to "${role}"`;
  return goal ? `Add a goal for a role under "${goal}"` : "Add a goal for a role";
}

/** A required choice among the roles or the company goals. */
function Choice({
  label,
  description,
  none,
  value,
  onChange,
  options,
}: {
  label: string;
  description: string;
  /** The words shown while nothing is chosen. */
  none: string;
  value: string;
  onChange: (value: string) => void;
  options: { value: string; label: string }[];
}) {
  return (
    <SelectField<string>
      label={label}
      size="lg"
      required
      description={description}
      value={value}
      onValueChange={(next) => onChange(next ?? "")}
      options={[{ value: "", label: none }, ...options]}
    />
  );
}

/** An individual goal of one role, under a company goal: its name and how it is marked. The same
 * dialog wherever a goal is added or changed (the Goals tab, a role's form, a person's results), so nobody goes to
 * another tab for it. */
export function KpiDialog({
  workspaceSlug,
  library,
  dialog,
  onClose,
  onSaved,
}: {
  workspaceSlug: string;
  library: TTeamosKpiLibrary;
  dialog: TKpiDialog;
  onClose: () => void;
  /** The library after the save, and the goal that was added, if one was. */
  onSaved: (next: TTeamosKpiLibrary, added?: TTeamosKpi) => void;
}) {
  const [kpi, setKpi] = useState(NEW_KPI);
  const [goalId, setGoalId] = useState("");
  const [roleId, setRoleId] = useState("");
  const [draft, setDraft] = useState<TMeasureDraft>(BY_HAND);
  const editing = dialog?.kpi;
  // A new goal added under a company goal is that goal's; one being changed may move to another.
  const fixedGoal = editing ? undefined : dialog?.goalId;
  const goal = library.goals.find((g) => g.id === (fixedGoal ?? goalId));
  // The role is given, or the goal has one already; otherwise it is chosen here, among the roles the reader changes.
  const fixedRole = editing?.role_id ?? dialog?.roleId;
  const role = library.roles.find((r) => r.id === (fixedRole ?? roleId));
  // A goal of one person alone: it has a weight of its own in place of a role.
  const personId = editing ? editing.person?.id : dialog?.personId;
  const person = editing?.person ?? library.people.find((p) => p.id === personId);

  useEffect(() => {
    if (!dialog) return;
    const k = dialog.kpi;
    setKpi(
      k
        ? { name: k.name, target: k.target, description: k.description, weight: k.weight ? String(k.weight) : "" }
        : NEW_KPI
    );
    setGoalId(k?.goal_id ?? dialog.goalId ?? "");
    setRoleId(k?.role_id ?? dialog.roleId ?? "");
    setDraft(draftOf(k));
  }, [dialog]);

  const submit = async () => {
    const { weight, ...words } = kpi;
    const whose = personId ? { person_id: personId, weight: Number(weight) } : { role_id: fixedRole ?? roleId };
    const data = { ...words, goal_id: fixedGoal ?? goalId, ...whose, ...measureOf(draft) };
    const next = editing
      ? await kpisService.change(workspaceSlug, "patch", `items/${editing.id}/`, data)
      : await kpisService.change(workspaceSlug, "post", "items/", data);
    const before = new Set(library.kpis.map((k) => k.id));
    onSaved(next, editing ? undefined : next.kpis.find((k) => !before.has(k.id)));
  };

  return (
    <StructureDialog
      open={dialog != null}
      title={titleOf(
        editing,
        person?.full_name,
        fixedRole ? role?.name : undefined,
        fixedGoal ? goal?.name : undefined
      )}
      submitLabel="Save"
      onClose={onClose}
      onSubmit={submit}
    >
      {!fixedRole && !personId && (
        <Choice
          label="Role"
          description="The role this is a goal of. A goal belongs to one role."
          none="Choose a role"
          value={roleId}
          onChange={setRoleId}
          options={library.roles
            .filter((r) => r.can_edit)
            .map((r) => ({ value: r.id, label: `${r.department ? `${r.department} › ` : ""}${r.name}` }))}
        />
      )}
      {!fixedGoal && (
        <Choice
          label="Company goal"
          description="The company goal this goal is part of."
          none="Choose a company goal"
          value={goalId}
          onChange={setGoalId}
          options={library.goals.map((g) => ({ value: g.id, label: g.name }))}
        />
      )}
      <InputField
        size="lg"
        orientation="vertical"
        name="name"
        label={personId ? "Goal" : "Goal for the role"}
        required
        value={kpi.name}
        onChange={(event) => setKpi({ ...kpi, name: event.target.value })}
      />
      {personId && (
        <InputField
          size="lg"
          orientation="vertical"
          type="number"
          name="weight"
          label="Weight, in percent"
          required
          description={`Part of ${person?.full_name ?? "the person"}'s 100%: the role's goals share what is left, in the proportions of the role's form.`}
          value={kpi.weight}
          onChange={(event) => setKpi({ ...kpi, weight: event.target.value })}
        />
      )}
      <MeasureBuilder workspaceSlug={workspaceSlug} draft={draft} onChange={setDraft} />
    </StructureDialog>
  );
}
