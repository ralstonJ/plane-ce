/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { useEffect, useState } from "react";
import Link from "next/link";
import useSWR from "swr";
import { Button } from "@makeplane/propel/components/button";
import { InputField } from "@makeplane/propel/components/input-field";
import { SelectField } from "@makeplane/propel/components/select-field";
import { day, plural } from "@/teamos/components/format";
import { StructureDialog, StructureTable, cell } from "@/teamos/components/structure/common";
import { toTeamosError } from "@/teamos/services/api.service";
import { kpisService } from "@/teamos/services/kpis.service";
import type { TTeamosKpiLibrary, TTeamosKpiMark, TTeamosKpiScorecard } from "@/teamos/types";
import { HowTag, MARK_KEYS, MarkBadge, RowMenu, attempt } from "./common";
import { KpiDialog } from "./kpi-dialog";
import type { TKpiDialog } from "./kpi-dialog";
import { RoleFormFields, rowsOf, saveForm } from "./roles";
import type { TFormRow } from "./roles";

type TEntry = { mark: TTeamosKpiMark | ""; note: string };
type TRow = TTeamosKpiScorecard["rows"][number];
const NO_ENTRY: TEntry = { mark: "", note: "" };

/** The work items behind a person's mark of a measured goal, for members of its project. */
function WorkItems({
  workspaceSlug,
  personId,
  year,
  quarter,
  row,
  onClose,
}: {
  workspaceSlug: string;
  personId: string;
  year: number;
  quarter: number;
  row: TRow | null;
  onClose: () => void;
}) {
  const { data, error } = useSWR(
    row ? `TEAMOS_KPI_WORK_${workspaceSlug}_${personId}_${row.kpi_id}_${year}_${quarter}` : null,
    () => kpisService.workItems(workspaceSlug, personId, row?.kpi_id ?? "", year, quarter),
    { revalidateOnFocus: false }
  );
  const explained = data?.work_items.some((item) => item.why) ?? false;
  return (
    <StructureDialog
      open={row != null}
      title={row ? `Work items behind "${row.name}"` : ""}
      submitLabel="Close"
      onClose={onClose}
      onSubmit={() => Promise.resolve()}
    >
      {row && (
        <p className="text-body-sm-regular text-secondary">
          {row.how}. {row.figure ?? "Nothing to count"}.
        </p>
      )}
      {error && (
        <p role="alert" className="text-body-sm-regular text-danger-primary">
          {toTeamosError(error).message}
        </p>
      )}
      {!data && !error && <p className="text-body-sm-regular text-tertiary">Reading the work items…</p>}
      {data && (
        <>
          <StructureTable
            head={["Work item", "Due", "Completed", ...(explained ? ["Counted as"] : [])]}
            empty="No work items are counted for this person in this quarter."
          >
            {data.work_items.map((item) => (
              <tr key={item.id}>
                <td className={cell}>
                  <Link href={`/${workspaceSlug}/browse/${item.key}/`} className="text-accent-primary hover:underline">
                    {item.key}
                  </Link>{" "}
                  {item.name}
                </td>
                <td className={`${cell} whitespace-nowrap`}>{day(item.due)}</td>
                <td className={`${cell} whitespace-nowrap`}>{item.completed ? day(item.completed) : item.state}</td>
                {explained && (
                  <td
                    className={`${cell} ${item.counts ? "text-success-primary" : item.counts == null ? "text-tertiary" : "text-danger-primary"}`}
                  >
                    {item.why}
                  </td>
                )}
              </tr>
            ))}
          </StructureTable>
          {data.more > 0 && (
            <p className="text-body-xs-regular text-tertiary">{plural(data.more, "work item")} more not shown.</p>
          )}
        </>
      )}
    </StructureDialog>
  );
}

/** A goal's weight: a button to change the goal when it is the person's own, to change the role's weights when
 * the reader may, and the figure alone otherwise. */
function WeightCell({
  row,
  own,
  personName,
  role,
  onGoal,
  onWeights,
}: {
  row: TRow;
  /** It is the person's own goal, and the reader marks them. */
  own: boolean;
  personName: string;
  role: TTeamosKpiLibrary["roles"][number] | undefined;
  onGoal: () => void;
  onWeights: () => void;
}) {
  return own ? (
    <button
      type="button"
      title="Change this goal and its weight"
      aria-label={`Weight of ${row.name}: ${row.weight}%. Change this goal`}
      className="rounded-md border border-subtle px-2 py-1 text-accent-primary tabular-nums hover:bg-layer-1"
      onClick={onGoal}
    >
      {row.weight}%
    </button>
  ) : role?.can_edit && !row.personal ? (
    <button
      type="button"
      title={
        row.form_weight !== undefined && row.form_weight !== row.weight
          ? `${row.form_weight}% on the form of ${role.name}; ${row.weight}% here, beside the goals that are ${personName}'s alone. Change the weights of ${role.name}`
          : `Change the weights of ${role.name}`
      }
      aria-label={`Weight of ${row.name}: ${row.weight}%. Change the weights of ${role.name}`}
      className="rounded-md border border-subtle px-2 py-1 text-accent-primary tabular-nums hover:bg-layer-1"
      onClick={onWeights}
    >
      {row.weight}%
    </button>
  ) : (
    <>{row.weight}%</>
  );
}

/** A goal's mark: a dropdown where the reader marks it by hand, else what it was given. */
function MarkCell({
  row,
  edits,
  mark,
  words,
  onMark,
}: {
  row: TRow;
  edits: boolean;
  mark: TEntry["mark"];
  words: TTeamosKpiLibrary["marks"];
  onMark: (mark: TEntry["mark"]) => void;
}) {
  return edits ? (
    <div className="mr-2 w-36">
      <SelectField<string>
        aria-label={`Mark of ${row.name}`}
        size="md"
        value={mark}
        onValueChange={(value) => onMark((value ?? "") as TEntry["mark"])}
        options={[
          { value: "", label: "No mark yet" },
          ...MARK_KEYS.map((key) => ({ value: key as string, label: words[key] })),
        ]}
      />
    </div>
  ) : row.mark ? (
    <MarkBadge mark={row.mark} words={words} />
  ) : (
    <span className="text-tertiary">—</span>
  );
}

/** One goal of the person's results: its weight, its result, its mark and note, and what may be done with it. */
function ScoreRow({
  row,
  chosen,
  canScore,
  canEdit,
  personName,
  role,
  words,
  onEntry,
  onGoal,
  onWeights,
  onBehind,
  onArchive,
  onDelete,
}: {
  row: TRow;
  /** What is chosen and typed for it, not saved yet. */
  chosen: TEntry;
  canScore: boolean;
  /** The reader changes goals (the instance admin or an admin of the workspace). */
  canEdit: boolean;
  personName: string;
  role: TTeamosKpiLibrary["roles"][number] | undefined;
  words: TTeamosKpiLibrary["marks"];
  onEntry: (change: Partial<TEntry>) => void;
  onGoal: () => void;
  onWeights: () => void;
  onBehind: () => void;
  onArchive: () => void;
  onDelete: () => void;
}) {
  const edits = canScore && !row.measured;
  return (
    <tr>
      <td className={`${cell} min-w-56`}>
        {row.name}
        <p className="text-body-xs-regular text-tertiary">
          {row.goal.name}
          {row.personal && ` · Only ${personName}`}
        </p>
      </td>
      <td className={cell}>
        <WeightCell
          row={row}
          own={Boolean(row.personal) && canScore && canEdit}
          personName={personName}
          role={role}
          onGoal={onGoal}
          onWeights={onWeights}
        />
      </td>
      <td className={cell}>
        {row.measured ? (
          <button
            type="button"
            title={row.how}
            aria-label={`See the work items behind ${row.name}`}
            className="text-left text-accent-primary hover:underline"
            onClick={onBehind}
          >
            {row.figure ?? "Nothing to count"}
          </button>
        ) : (
          <HowTag measured={false} how={row.how} />
        )}
      </td>
      <td className={cell}>
        <MarkCell row={row} edits={edits} mark={chosen.mark} words={words} onMark={(mark) => onEntry({ mark })} />
      </td>
      <td className={cell}>
        {edits ? (
          <InputField
            size="md"
            orientation="vertical"
            name={`note-${row.kpi_id}`}
            aria-label={`Note on ${row.name}`}
            value={chosen.note}
            onChange={(event) => onEntry({ note: event.target.value })}
          />
        ) : (
          row.note || "—"
        )}
      </td>
      {canEdit && (
        <td className={cell}>
          <RowMenu
            label={`Actions for the goal ${row.name}`}
            items={[
              {
                label: row.personal ? "Change the goal" : "Change how it is marked",
                onClick: onGoal,
              },
              ...(row.personal && canScore
                ? [
                    { label: "Archive", onClick: onArchive },
                    {
                      label: "Delete",
                      danger: true,
                      onClick: onDelete,
                    },
                  ]
                : []),
            ]}
          />
        </td>
      )}
    </tr>
  );
}

/** Says who marks the person, to a reader who does not. */
function WhoMarks({ me }: { me: boolean }) {
  return (
    <p className="max-w-2xl rounded-md border border-subtle bg-layer-1 px-3 py-2 text-body-sm-regular text-secondary">
      {me ? "Your line manager marks your goals." : "A person is marked by those above them in the org chart."}
    </p>
  );
}

/** Asks before a person's own goal is deleted for good. */
function DeleteGoalDialog({
  doomed,
  onClose,
  onDelete,
}: {
  doomed: { id: string; name: string } | null;
  onClose: () => void;
  onDelete: (id: string) => Promise<void>;
}) {
  return (
    <StructureDialog
      open={doomed != null}
      title={`Delete the goal "${doomed?.name ?? ""}"?`}
      submitLabel="Delete"
      danger
      onClose={onClose}
      onSubmit={async () => {
        if (doomed) await onDelete(doomed.id);
      }}
    >
      <p className="text-body-sm-regular text-secondary">
        It is deleted for good, with the marks given for it in every quarter. To keep the marks and be able to bring it
        back, archive it instead.
      </p>
    </StructureDialog>
  );
}

/** The goals and weights of the person's role, changed without leaving their results. */
function WeightsDialog({
  workspaceSlug,
  library,
  role,
  rows,
  onRows,
  onChanged,
}: {
  workspaceSlug: string;
  library: TTeamosKpiLibrary;
  role: TTeamosKpiLibrary["roles"][number] | undefined;
  /** The form as it is being changed; null: the dialog is closed. */
  rows: TFormRow[] | null;
  onRows: (rows: TFormRow[] | null) => void;
  onChanged: (next: TTeamosKpiLibrary) => void;
}) {
  return (
    <StructureDialog
      open={rows != null && role != null}
      title={`Goals and weights of ${role?.name ?? "the role"}`}
      submitLabel="Save"
      onClose={() => onRows(null)}
      onSubmit={async () => {
        if (role && rows) onChanged(await saveForm(workspaceSlug, role, rows));
      }}
    >
      {role && rows && (
        <>
          <p className="text-body-sm-regular text-secondary">
            {role.holders.length > 1
              ? `These are the goals of everyone who holds this role: ${role.holders.join(", ")}.`
              : "These are the goals of everyone who holds this role."}
          </p>
          <RoleFormFields
            workspaceSlug={workspaceSlug}
            library={library}
            role={role}
            rows={rows}
            onRows={onRows}
            onChanged={onChanged}
          />
        </>
      )}
    </StructureDialog>
  );
}

/** KPIs › Performance: a person's goals of the quarter the page shows, with their marks. A goal marked by hand has a dropdown (Not
 * met, Met, Exceeded) and a note for the line manager or admin who marks; a goal marked from work items shows its figure and its
 * mark, and the work items behind it. */
export function KpiScores({
  workspaceSlug,
  library,
  personId,
  onPerson,
  onChanged,
}: {
  workspaceSlug: string;
  library: TTeamosKpiLibrary;
  personId: string;
  onPerson: (id: string) => void;
  onChanged: (next: TTeamosKpiLibrary) => void;
}) {
  const { people } = library;
  const [entries, setEntries] = useState<Record<string, TEntry>>({});
  const [saving, setSaving] = useState(false);
  const [behind, setBehind] = useState<TRow | null>(null);
  const [goal, setGoal] = useState<TKpiDialog>(null);
  const [doomed, setDoomed] = useState<{ id: string; name: string } | null>(null);
  // The role's goals and weights, while they are being changed from here.
  const [form, setForm] = useState<TFormRow[] | null>(null);
  const person = people.find((p) => p.id === personId) ?? people.find((p) => p.is_me) ?? people[0];
  const { year, quarter } = library.quarter;
  const ahead = library.quarter.when === "ahead";
  const card = useSWR(
    person ? `TEAMOS_KPI_SCORES_${workspaceSlug}_${person.id}_${year}-${quarter}_${library.quarter.goals}` : null,
    () => kpisService.scores(workspaceSlug, person.id, year, quarter),
    { revalidateOnFocus: false }
  );
  const data = card.data;

  useEffect(() => {
    if (!data) return;
    setEntries(Object.fromEntries(data.rows.map((row) => [row.kpi_id, { mark: row.mark ?? "", note: row.note }])));
  }, [data]);

  if (!person) {
    return (
      <p className="max-w-2xl text-body-sm-regular text-tertiary">
        You are not in the org chart, so there are no results for you to read.
      </p>
    );
  }

  const role = library.roles.find((r) => r.id === data?.role.id);
  const words = data?.marks ?? library.marks;
  // A quarter is marked once it has begun.
  const canScore = (data?.can_score ?? false) && !ahead;
  const byHand = data?.rows.filter((row) => !row.measured) ?? [];
  const set = (kpiId: string, change: Partial<TEntry>) =>
    setEntries({ ...entries, [kpiId]: { ...(entries[kpiId] ?? NO_ENTRY), ...change } });
  const archive = async (row: TRow) => {
    const next = await attempt(
      () => kpisService.change(workspaceSlug, "post", `items/${row.kpi_id}/archive/`),
      `Archived the goal "${row.name}".`
    );
    if (!next) return;
    onChanged(next);
    await card.mutate();
  };
  const save = async () => {
    setSaving(true);
    try {
      const answer = await attempt(
        () =>
          kpisService.setScores(
            workspaceSlug,
            person.id,
            year,
            quarter,
            byHand.map((row) => {
              const chosen = entries[row.kpi_id] ?? NO_ENTRY;
              return { kpi_id: row.kpi_id, mark: chosen.mark || null, note: chosen.note };
            })
          ),
        `Saved ${person.full_name}'s marks for Q${quarter} ${year}.`
      );
      if (answer) await card.mutate(answer, { revalidate: false });
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap gap-4">
        <div className="w-72">
          <SelectField<string>
            label="Person"
            size="md"
            value={person.id}
            onValueChange={(value) => value && onPerson(value)}
            options={people.map((p) => ({
              value: p.id,
              label: `${p.full_name} (${p.role_name})${p.is_me ? " · you" : ""}`,
            }))}
          />
        </div>
      </div>

      {card.error && (
        <p role="alert" className="text-body-sm-regular text-danger-primary">
          The results could not be read: {toTeamosError(card.error).message}
        </p>
      )}
      {!data && !card.error && <p className="text-body-sm-regular text-tertiary">Reading the results…</p>}
      {data && (
        <>
          {ahead && (
            <p className="max-w-2xl text-body-sm-regular text-tertiary">
              {library.quarter.label} has not begun: these are its goals, and they are marked once it begins.
            </p>
          )}
          {!canScore && !ahead && <WhoMarks me={person.is_me} />}
          <StructureTable
            head={["Goal", "Weight", "Result", "Mark", "Note", ...(library.can_edit ? [""] : [])]}
            empty={
              role?.can_edit
                ? `The role ${data.role.name} has no goals for ${library.quarter.label} yet: add them on the Goals tab.`
                : `The role ${data.role.name} has no goals for ${library.quarter.label}.`
            }
          >
            {data.rows.map((row) => (
              <ScoreRow
                key={row.kpi_id}
                row={row}
                chosen={entries[row.kpi_id] ?? NO_ENTRY}
                canScore={canScore}
                canEdit={library.can_edit}
                personName={data.person.full_name}
                role={role}
                words={words}
                onEntry={(change) => set(row.kpi_id, change)}
                onGoal={() => setGoal({ kpi: library.kpis.find((k) => k.id === row.kpi_id) })}
                onWeights={() => role && setForm(rowsOf(role, library.kpis))}
                onBehind={() => setBehind(row)}
                onArchive={() => void archive(row)}
                onDelete={() => setDoomed({ id: row.kpi_id, name: row.name })}
              />
            ))}
          </StructureTable>
          <div className="flex flex-wrap gap-2">
            {canScore && byHand.length > 0 && (
              <Button
                variant="primary"
                size="md"
                stretch="auto"
                label="Save the marks"
                loading={saving}
                onClick={() => void save()}
              />
            )}
            {(data.can_score ?? false) && library.can_edit && (
              <Button
                variant="secondary"
                size="md"
                stretch="auto"
                label={`Add a goal for ${data.person.full_name} only`}
                onClick={() => setGoal({ personId: data.person.id })}
              />
            )}
          </div>
        </>
      )}
      <DeleteGoalDialog
        doomed={doomed}
        onClose={() => setDoomed(null)}
        onDelete={async (id) => {
          onChanged(await kpisService.change(workspaceSlug, "delete", `items/${id}/`));
          await card.mutate();
        }}
      />
      <KpiDialog
        workspaceSlug={workspaceSlug}
        library={library}
        dialog={goal}
        onClose={() => setGoal(null)}
        onSaved={(next) => {
          onChanged(next);
          void card.mutate();
        }}
      />
      <WeightsDialog
        workspaceSlug={workspaceSlug}
        library={library}
        role={role}
        rows={form}
        onRows={setForm}
        onChanged={(next) => {
          onChanged(next);
          void card.mutate();
        }}
      />
      <WorkItems
        workspaceSlug={workspaceSlug}
        personId={person.id}
        year={year}
        quarter={quarter}
        row={behind}
        onClose={() => setBehind(null)}
      />
    </div>
  );
}
