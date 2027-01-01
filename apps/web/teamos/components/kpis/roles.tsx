/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { useEffect, useState } from "react";
import { Button } from "@makeplane/propel/components/button";
import { InputField } from "@makeplane/propel/components/input-field";
import { SelectField } from "@makeplane/propel/components/select-field";
import { plural } from "@/teamos/components/format";
import { StructureDialog } from "@/teamos/components/structure/common";
import { kpisService } from "@/teamos/services/kpis.service";
import type { TTeamosKpiLibrary } from "@/teamos/types";
import { HowTag, RowMenu, attempt } from "./common";
import type { TKpiTabProps } from "./common";
import { KpiDialog } from "./kpi-dialog";
import type { TKpiDialog } from "./kpi-dialog";

export type TFormRow = { kpi_id: string; weight: string };
type TRole = TTeamosKpiLibrary["roles"][number];

/** A role's goals: those on its form with their weights, then those of the role that have no weight yet. */
export const rowsOf = (role: TRole | undefined, kpis: TTeamosKpiLibrary["kpis"]): TFormRow[] => {
  const form = (role?.form ?? []).map((row) => ({ kpi_id: row.kpi_id, weight: String(row.weight) }));
  const rest = kpis.filter((k) => role && k.role_id === role.id && !form.some((row) => row.kpi_id === k.id));
  return [...form, ...rest.map((k) => ({ kpi_id: k.id, weight: "" }))];
};
/** The role's goals after a change on the server, keeping the weights typed and not yet saved. */
const merged = (rows: TFormRow[], next: TTeamosKpiLibrary, roleId: string): TFormRow[] =>
  rowsOf(
    next.roles.find((r) => r.id === roleId),
    next.kpis
  ).map((row) => rows.find((r) => r.kpi_id === row.kpi_id) ?? row);
const keyOf = (rows: TFormRow[]) => rows.map((row) => `${row.kpi_id}:${Number(row.weight) || 0}`).join(",");
export const totalOf = (rows: TFormRow[]) => rows.reduce((sum, row) => sum + (Number(row.weight) || 0), 0);
export const saveForm = (workspaceSlug: string, role: TRole, rows: TFormRow[]) =>
  kpisService.setForm(
    workspaceSlug,
    role.id,
    rows.map((row) => ({ kpi_id: row.kpi_id, weight: Number(row.weight) }))
  );

/** A role's goals as a list: each with its weight and a menu (change it, archive it), then "Add a goal", which
 * makes a goal of this role alone: goals are not shared between roles. The weights total 100%. Under it, the
 * role's archived goals, each with "Restore". */
export function RoleFormFields({
  workspaceSlug,
  library,
  role,
  rows,
  onRows,
  onChanged,
}: {
  workspaceSlug: string;
  library: TTeamosKpiLibrary;
  role: TRole;
  rows: TFormRow[];
  onRows: (rows: TFormRow[]) => void;
  onChanged: (next: TTeamosKpiLibrary) => void;
}) {
  const [dialog, setDialog] = useState<TKpiDialog>(null);
  const [doomed, setDoomed] = useState<{ id: string; name: string } | null>(null);
  const { kpis, goals } = library;
  const canEdit = role.can_edit;
  // The role's own archived goals: a person's own goals are on their results.
  const archived = role.archived.filter((old) => !old.person);
  const total = totalOf(rows);
  // Under each goal, the company goal it is part of.
  const groupName = (kpiId: string) => goals.find((g) => g.id === kpis.find((k) => k.id === kpiId)?.goal_id)?.name;
  const move = async (path: string, method: "post" | "delete", done: string) => {
    const next = await attempt(() => kpisService.change(workspaceSlug, method, path), done);
    if (!next) return;
    onChanged(next);
    onRows(merged(rows, next, role.id));
  };

  return (
    <div className="flex flex-col gap-3">
      {rows.length === 0 && (
        <p className="text-body-sm-regular text-tertiary">
          {canEdit ? "No goals yet: add the first one below." : "This role has no goals yet."}
        </p>
      )}
      <ul className="flex flex-col divide-y divide-subtle rounded-md border border-subtle empty:hidden">
        {rows.map((row) => {
          const kpi = kpis.find((k) => k.id === row.kpi_id);
          return (
            <li key={row.kpi_id} className="flex items-center gap-3 px-3 py-2">
              <div className="min-w-0 flex-1">
                <p className="truncate text-body-sm-regular text-primary">{kpi?.name}</p>
                <p className="truncate text-body-xs-regular text-tertiary">{groupName(row.kpi_id)}</p>
              </div>
              {kpi && <HowTag measured={kpi.measure != null} how={kpi.how} />}
              {canEdit ? (
                <div className="flex flex-shrink-0 items-center gap-1">
                  <div className="w-20">
                    <InputField
                      size="md"
                      orientation="vertical"
                      type="number"
                      name={`weight-${row.kpi_id}`}
                      aria-label={`Weight of ${kpi?.name ?? "the goal"}, in percent`}
                      value={row.weight}
                      onChange={(event) =>
                        onRows(rows.map((r) => (r.kpi_id === row.kpi_id ? { ...r, weight: event.target.value } : r)))
                      }
                    />
                  </div>
                  <span className="text-body-sm-regular text-tertiary">%</span>
                </div>
              ) : (
                <span className="text-body-sm-regular text-secondary tabular-nums">{row.weight}%</span>
              )}
              {canEdit && (
                <RowMenu
                  label={`Actions for the goal ${kpi?.name ?? ""}`}
                  items={[
                    ...(library.can_edit && kpi
                      ? [{ label: "Change how it is marked", onClick: () => setDialog({ kpi }) }]
                      : []),
                    {
                      label: "Archive",
                      onClick: () =>
                        void move(`items/${row.kpi_id}/archive/`, "post", `Archived the goal "${kpi?.name ?? ""}".`),
                    },
                    {
                      label: "Delete",
                      danger: true,
                      onClick: () => setDoomed({ id: row.kpi_id, name: kpi?.name ?? "" }),
                    },
                  ]}
                />
              )}
            </li>
          );
        })}
      </ul>
      {rows.length > 0 && (
        <p
          role="status"
          className={`text-body-sm-medium ${total === 100 && rows.every((row) => Number(row.weight) >= 1) ? "text-success-primary" : "text-danger-primary"}`}
        >
          The weights total {total}%{total === 100 ? "." : ": they must total 100%."}
          {rows.some((row) => !(Number(row.weight) >= 1)) && " Give every goal a weight, or archive it."}
        </p>
      )}
      {canEdit && library.can_edit && (
        <div>
          <Button
            variant="secondary"
            size="md"
            stretch="auto"
            label="Add a goal"
            aria-label={`Add a goal to ${role.name}`}
            onClick={() => setDialog({ roleId: role.id })}
          />
        </div>
      )}
      {archived.length > 0 && (
        <details className="rounded-md border border-subtle px-3 py-2">
          <summary className="cursor-pointer text-body-sm-medium text-secondary">
            Archived goals ({archived.length})
          </summary>
          <ul className="mt-2 flex flex-col divide-y divide-subtle">
            {archived.map((old) => (
              <li key={old.id} className="flex items-center gap-3 py-1.5">
                <span className="min-w-0 flex-1 truncate text-body-sm-regular text-secondary">{old.name}</span>
                {canEdit && library.can_edit && (
                  <Button
                    variant="ghost"
                    size="sm"
                    stretch="auto"
                    label="Restore"
                    aria-label={`Restore the goal ${old.name}`}
                    onClick={() => void move(`items/${old.id}/restore/`, "post", `Restored the goal "${old.name}".`)}
                  />
                )}
                {canEdit && library.can_edit && (
                  <Button
                    variant="ghost"
                    size="sm"
                    stretch="auto"
                    label="Delete"
                    aria-label={`Delete the goal ${old.name}`}
                    onClick={() => setDoomed(old)}
                  />
                )}
              </li>
            ))}
          </ul>
        </details>
      )}
      {/* React sends a submit in the goal's dialog up to a form this list is in: it stops here, so saving a goal
          does not save the role's form with it. */}
      <div onSubmit={(event) => event.stopPropagation()}>
        <StructureDialog
          open={doomed != null}
          title={`Delete the goal "${doomed?.name ?? ""}"?`}
          submitLabel="Delete"
          danger
          onClose={() => setDoomed(null)}
          onSubmit={async () => {
            if (!doomed) return;
            const next = await kpisService.change(workspaceSlug, "delete", `items/${doomed.id}/`);
            onChanged(next);
            onRows(merged(rows, next, role.id));
          }}
        >
          <p className="text-body-sm-regular text-secondary">
            It is deleted for good, with the marks given for it in every quarter, and it leaves this role&apos;s form.
            To keep the marks and be able to bring it back, archive it instead.
          </p>
        </StructureDialog>
        <KpiDialog
          workspaceSlug={workspaceSlug}
          library={library}
          dialog={dialog}
          onClose={() => setDialog(null)}
          onSaved={(next) => {
            onChanged(next);
            onRows(merged(rows, next, role.id));
          }}
        />
      </div>
    </div>
  );
}

/** Goals › Role forms: a role's goals with their weights, for the instance admin and the workspace's admins, who
 * change any role's. The same list opens from a person's results. */
export function KpiRoles({ workspaceSlug, library, onChanged }: TKpiTabProps) {
  const { roles, kpis } = library;
  const [roleId, setRoleId] = useState(() => (roles.find((r) => r.can_edit) ?? roles[0])?.id ?? "");
  const [rows, setRows] = useState<TFormRow[]>([]);
  const [saving, setSaving] = useState(false);
  const role = roles.find((r) => r.id === roleId);
  const saved = keyOf(rowsOf(role, kpis));

  // The form as it is saved, whenever another role is chosen or a save answers.
  useEffect(() => {
    // A weight typed and not saved yet is kept when a goal is added, archived or restored.
    setRows((typed) => rowsOf(role, kpis).map((row) => typed.find((r) => r.kpi_id === row.kpi_id) ?? row));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [roleId, saved]);

  if (!role) return <p className="text-body-sm-regular text-tertiary">The org structure has no roles yet.</p>;

  const total = totalOf(rows);
  const changed = keyOf(rows) !== saved;
  const save = async () => {
    setSaving(true);
    try {
      const answer = await attempt(() => saveForm(workspaceSlug, role, rows), `Saved the goals of "${role.name}".`);
      if (answer) onChanged(answer);
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="flex max-w-3xl flex-col gap-4">
      <div className="max-w-md">
        <SelectField<string>
          label="Role"
          size="md"
          description={role.holders.length ? `Held by ${role.holders.join(", ")}.` : "Nobody holds this role today."}
          value={roleId}
          onValueChange={(value) => value && setRoleId(value)}
          options={roles.map((r) => ({
            value: r.id,
            label: `${r.name}${r.department ? ` (${r.department})` : ""}${r.form.length ? ` · ${plural(r.form.length, "goal")}` : ""}`,
          }))}
        />
      </div>
      {!role.can_edit && (
        <p className="max-w-2xl rounded-md border border-subtle bg-layer-1 px-3 py-2 text-body-sm-regular text-secondary">
          Only the instance admin or an admin of the workspace changes a role&apos;s form. You can read this form.
        </p>
      )}
      <RoleFormFields
        workspaceSlug={workspaceSlug}
        library={library}
        role={role}
        rows={rows}
        onRows={setRows}
        onChanged={onChanged}
      />
      {role.can_edit && (
        <div>
          <Button
            variant="primary"
            size="md"
            stretch="auto"
            label="Save the form"
            loading={saving}
            disabled={
              !changed || (rows.length > 0 && (total !== 100 || rows.some((row) => !(Number(row.weight) >= 1))))
            }
            onClick={() => void save()}
          />
        </div>
      )}
    </div>
  );
}
