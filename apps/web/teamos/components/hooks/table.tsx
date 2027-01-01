/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

/**
 * A table from a file (apps/api/plane/teamos/intake_csv.py): the rows of a CSV file become work items through a
 * hook. "Import a table", on a project's Hooks page, reads a new table: it shows where each column would go, and
 * makes what the project lacks for it (the states, the fields, a template and the table's hook) before its rows.
 * "Import a file", on a hook's page, sends a later file of the same table through that hook. The rows go a part at
 * a time, so a long file shows how far it is.
 */

import { useRef, useState } from "react";
import Link from "next/link";
import { useSWRConfig } from "swr";
import { Button } from "@makeplane/propel/components/button";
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
import { setToast } from "@plane/blocks/toast";
import { plural } from "@/teamos/components/format";
import { StructureDialog } from "@/teamos/components/structure/common";
import { toTeamosError } from "@/teamos/services/api.service";
import { TeamosHooksService } from "@/teamos/services/hooks.service";
import type {
  TTeamosDeliveryResult,
  TTeamosHook,
  TTeamosCsvColumn,
  TTeamosCsvFile,
  TTeamosCsvPlan,
  TTeamosCsvReading,
  TTeamosCsvRows,
} from "@/teamos/types";

const tablesService = new TeamosHooksService();

/** A request holds the file as base64, a third longer than the file, within the 5 MB Plane takes. */
const MAX_BYTES = 3.5 * 1024 * 1024;
const FIELD = "field";
const NOTHING = "nothing";
const NO_COLUMN = "";
const DATE_PARTS = new Set(["start_date", "target_date", "created_at", "completed_at"]);
const GROUP_WORDS: Record<string, string> = {
  backlog: "Backlog",
  unstarted: "Not started",
  started: "Started",
  completed: "Completed",
  cancelled: "Cancelled",
};
/** Refused rows shown in the result; the hook's log has every one. */
const REFUSED_SHOWN = 50;

const two = (n: number) => String(n).padStart(2, "0");

/** The chosen file as the API takes it: its bytes in base64, and the day it was last saved. */
async function fileOf(chosen: File): Promise<TTeamosCsvFile> {
  if (chosen.size > MAX_BYTES) {
    throw new Error(`"${chosen.name}" is too large to send (over 3.5 MB): split the table into smaller files.`);
  }
  const bytes = new Uint8Array(await chosen.arrayBuffer());
  let binary = "";
  for (let at = 0; at < bytes.length; at += 0x8000) {
    binary += String.fromCharCode(...bytes.subarray(at, at + 0x8000));
  }
  const saved = new Date(chosen.lastModified);
  return {
    name: chosen.name,
    content: btoa(binary),
    saved: `${saved.getFullYear()}-${two(saved.getMonth() + 1)}-${two(saved.getDate())}`,
  };
}

/** A hidden file input and the function that opens it; the same file can be chosen twice in a row. */
function useFileChoice(what: string, onChosen: (chosen: File) => void) {
  const input = useRef<HTMLInputElement>(null);
  const element = (
    <input
      ref={input}
      type="file"
      accept=".csv,.zip,text/csv,application/zip"
      className="hidden"
      aria-label={what}
      onChange={(event) => {
        const chosen = event.target.files?.[0];
        event.target.value = "";
        if (chosen) onChosen(chosen);
      }}
    />
  );
  return { element, open: () => input.current?.click() };
}

// ---- the rows, a part at a time ---------------------------------------------------------------------------------
type TRun = {
  file: string;
  hook: TTeamosHook;
  /** Rows done so far, and how many the file has (unknown until the first part answers). */
  done: number;
  rows: number | null;
  counts: Record<TTeamosDeliveryResult, number>;
  refused: TTeamosCsvRows["refused"];
  finished: boolean;
  error: string | null;
};

const NO_COUNTS: Record<TTeamosDeliveryResult, number> = { created: 0, updated: 0, refused: 0, ignored: 0 };

function withPart(run: TRun, part: TTeamosCsvRows): TRun {
  return {
    ...run,
    done: part.next,
    rows: part.rows,
    counts: {
      created: run.counts.created + part.counts.created,
      updated: run.counts.updated + part.counts.updated,
      refused: run.counts.refused + part.counts.refused,
      ignored: run.counts.ignored + part.counts.ignored,
    },
    refused: [...run.refused, ...part.refused],
    finished: !part.more,
  };
}

/** Sends a file's rows through a hook, part after part, and shows how far it is and what became of them. */
function useTableRun(workspaceSlug: string, projectId: string, onDone: () => void) {
  const [run, setRun] = useState<TRun | null>(null);
  const { mutate } = useSWRConfig();

  const start = async (hook: TTeamosHook, file: TTeamosCsvFile) => {
    let current: TRun = {
      file: file.name,
      hook,
      done: 0,
      rows: null,
      counts: NO_COUNTS,
      refused: [],
      finished: false,
      error: null,
    };
    setRun(current);
    // Each request is one part: the next starts where the answer says, until the file's last row.
    const goOn = async (from: number): Promise<void> => {
      const part = await tablesService.importRows(workspaceSlug, projectId, hook.id, file, from);
      current = withPart(current, part);
      setRun(current);
      if (part.more) await goOn(part.next);
    };
    try {
      await goOn(0);
    } catch (failure) {
      current = { ...current, finished: true, error: toTeamosError(failure).message };
      setRun(current);
    }
    // The hook's page shows its log: the rows just imported are in it.
    void mutate((key) => typeof key === "string" && key.startsWith(`TEAMOS_HOOK_DELIVERIES_${hook.id}_`));
    onDone();
  };

  const dialog = run ? (
    <TableRunDialog workspaceSlug={workspaceSlug} projectId={projectId} run={run} onClose={() => setRun(null)} />
  ) : null;
  return { start, dialog, running: run !== null && !run.finished };
}

/** What the dialog is called: a file that was refused whole, or that stopped part way, was not "imported". */
function titleOf(run: TRun) {
  if (!run.finished) return `Importing "${run.file}"`;
  if (!run.error) return `Imported "${run.file}"`;
  return run.done > 0 ? `"${run.file}" stopped part way` : `"${run.file}" was not imported`;
}

function TableRunDialog({
  workspaceSlug,
  projectId,
  run,
  onClose,
}: {
  workspaceSlug: string;
  projectId: string;
  run: TRun;
  onClose: () => void;
}) {
  const { counts } = run;
  return (
    // It stays open while rows are still going in: closing it would hide how far they are, not stop them.
    <Dialog open onOpenChange={(isOpen) => !isOpen && run.finished && onClose()}>
      <DialogContent size="md">
        <DialogMain>
          <DialogHeader>
            <DialogHeading>
              <DialogTitle>{titleOf(run)}</DialogTitle>
            </DialogHeading>
          </DialogHeader>
          <DialogBody tabIndex={0}>
            <div className="flex flex-col gap-3">
              {!run.finished && (
                <p role="status" className="text-body-sm-regular text-secondary">
                  {run.rows === null
                    ? "Reading the file. Keep this page open."
                    : `${run.done.toLocaleString()} of ${run.rows.toLocaleString()} rows so far. Keep this page open.`}
                </p>
              )}
              {run.error && (
                <p role="alert" className="text-body-sm-regular text-danger-primary">
                  {run.done > 0 && `It stopped after ${run.done.toLocaleString()} rows: `}
                  {run.error}
                </p>
              )}
              {(run.done > 0 || (run.finished && !run.error)) && (
                <p className="text-body-sm-regular text-primary">
                  {plural(counts.created, "work item")} made, {counts.updated.toLocaleString()} updated,{" "}
                  {plural(counts.refused, "row")} left out.
                </p>
              )}
              {run.refused.length > 0 && (
                <ul aria-label="Rows left out" className="flex flex-col gap-1">
                  {run.refused.slice(0, REFUSED_SHOWN).map((row) => (
                    <li key={row.row} className="text-body-sm-regular text-secondary">
                      Row {row.row}: {row.reason}
                    </li>
                  ))}
                  {run.refused.length > REFUSED_SHOWN && (
                    <li className="text-body-sm-regular text-tertiary">
                      And {(run.refused.length - REFUSED_SHOWN).toLocaleString()} more: the hook's log has every one.
                    </li>
                  )}
                </ul>
              )}
              {run.finished && (
                <p className="text-body-sm-regular text-secondary">
                  The hook{" "}
                  <Link
                    href={`/${workspaceSlug}/settings/projects/${projectId}/hooks/${run.hook.id}/`}
                    className="text-accent-primary hover:underline"
                  >
                    {run.hook.name}
                  </Link>{" "}
                  keeps where each column goes and has every row in its log. A later file of the same table goes through
                  it: Import a file, on its page.
                </p>
              )}
            </div>
          </DialogBody>
        </DialogMain>
        <DialogActions>
          <Button
            variant="secondary"
            size="md"
            stretch="auto"
            label="Close"
            disabled={!run.finished}
            onClick={onClose}
          />
        </DialogActions>
      </DialogContent>
    </Dialog>
  );
}

// ---- a new table: where each column goes -----------------------------------------------------------------------
type TChoice = { to: string; label: string; type: string };

type TForm = {
  hook: string;
  template: string;
  columns: Record<string, TChoice>;
  /** The column a row is found again by; NO_COLUMN: every import makes new work items. */
  foundBy: string;
  /** The group of each state the project lacks, by the state's name. */
  groups: Record<string, string>;
};

function formOf(reading: TTeamosCsvReading): TForm {
  return {
    hook: reading.names.hook,
    template: reading.names.template,
    columns: Object.fromEntries(
      reading.columns.map((column) => [
        column.name,
        { to: column.to, label: column.field.label, type: column.field.type },
      ])
    ),
    foundBy: reading.found_by[0] ?? NO_COLUMN,
    groups: {},
  };
}

/** The column that fills the state, and the states its rows name which the project lacks. */
function newStates(reading: TTeamosCsvReading, form: TForm) {
  const column = reading.columns.find((c) => form.columns[c.name]?.to === "state");
  return { column, lacking: (column?.values ?? []).filter((value) => value.state === null) };
}

function planOf(reading: TTeamosCsvReading, form: TForm): TTeamosCsvPlan {
  return {
    hook: form.hook,
    template: form.template,
    columns: reading.columns.map((column) => {
      const choice = form.columns[column.name] ?? { to: column.to, label: column.field.label, type: column.field.type };
      return { name: column.name, to: choice.to, key: column.field.key, label: choice.label, type: choice.type };
    }),
    found_by: form.foundBy === NO_COLUMN ? [] : [form.foundBy],
    states: newStates(reading, form).lacking.map((value) => ({
      name: value.value,
      group: form.groups[value.value] ?? value.group,
    })),
  };
}

/** What a column holds, under its name: how many rows have it, a few of them, and its dates as they are read. */
function columnWords(reading: TTeamosCsvReading, column: TTeamosCsvColumn, asDate: boolean) {
  const filled = `In ${column.filled.toLocaleString()} of ${reading.rows.toLocaleString()} rows`;
  if (column.filled === 0) return "Empty in every row.";
  if (asDate && column.is_date) return `${filled}. Read as: ${column.read_as.filter(Boolean).join(", ")}.`;
  if (asDate) {
    return `${filled}, such as: ${column.samples.join(" · ")}. Not every row's reads as a date: a row whose does not is left out, with the reason.`;
  }
  return `${filled}, such as: ${column.samples.join(" · ")}.`;
}

function ColumnChoice({
  reading,
  column,
  choice,
  onChange,
}: {
  reading: TTeamosCsvReading;
  column: TTeamosCsvColumn;
  choice: TChoice;
  onChange: (change: Partial<TChoice>) => void;
}) {
  const isField = choice.to === FIELD;
  const asDate = DATE_PARTS.has(choice.to) || (isField && choice.type === "date");
  return (
    <div className="flex flex-col gap-2 rounded-md border border-subtle p-3">
      <SelectField<string>
        label={column.name}
        size="md"
        hint={columnWords(reading, column, asDate)}
        value={choice.to}
        onValueChange={(value) => onChange({ to: value ?? NOTHING })}
        options={reading.parts.map((part) => ({ value: part.key, label: part.label }))}
      />
      {isField && column.field.known && (
        <p className="text-body-xs-regular text-tertiary">
          The workspace has this field already: "{column.field.label}". It is used again.
        </p>
      )}
      {isField && !column.field.known && (
        <div className="grid grid-cols-2 gap-2">
          <InputField
            size="md"
            orientation="vertical"
            name={`field-label-${column.field.key}`}
            label="The new field's label"
            value={choice.label}
            onChange={(event) => onChange({ label: event.target.value })}
          />
          <SelectField<string>
            label="Its type"
            size="md"
            value={choice.type}
            onValueChange={(value) => onChange({ type: value ?? "text" })}
            options={reading.field_types.map((type) => ({ value: type.key, label: type.label }))}
          />
        </div>
      )}
    </div>
  );
}

function TableDialog({
  projectName,
  reading,
  onClose,
  onSubmit,
}: {
  projectName: string;
  reading: TTeamosCsvReading | null;
  onClose: () => void;
  onSubmit: (plan: TTeamosCsvPlan) => Promise<void>;
}) {
  const [form, setForm] = useState<TForm | null>(null);
  const [openedFor, setOpenedFor] = useState<TTeamosCsvReading | null>(null);
  if (reading !== openedFor) {
    setOpenedFor(reading);
    setForm(reading ? formOf(reading) : null);
  }
  if (!reading || !form) return null;
  const set = (change: Partial<TForm>) => setForm((current) => (current ? { ...current, ...change } : current));
  const states = newStates(reading, form);

  return (
    <StructureDialog
      open
      title={`Import "${reading.file}"`}
      submitLabel={`Import ${reading.rows.toLocaleString()} rows`}
      onClose={onClose}
      onSubmit={() => onSubmit(planOf(reading, form))}
    >
      <p className="text-body-sm-regular text-secondary">
        Each of its {reading.rows.toLocaleString()} rows becomes a work item of the {projectName} project. Check where
        each column goes. What the project lacks for it is made first: the states, the fields, a template that holds
        them, and a hook that keeps where each column goes, for the next file of this table.
      </p>
      <div className="grid grid-cols-2 gap-2">
        <InputField
          size="md"
          orientation="vertical"
          name="table-hook"
          label="The hook's name"
          value={form.hook}
          onChange={(event) => set({ hook: event.target.value })}
        />
        <InputField
          size="md"
          orientation="vertical"
          name="table-template"
          label="The template's name"
          value={form.template}
          onChange={(event) => set({ template: event.target.value })}
        />
      </div>
      <fieldset className="flex flex-col gap-2">
        <legend className="mb-2 text-body-sm-medium text-primary">Where each column goes</legend>
        {reading.columns.map((column) => {
          const choice = form.columns[column.name];
          if (!choice) return null;
          return (
            <ColumnChoice
              key={column.name}
              reading={reading}
              column={column}
              choice={choice}
              onChange={(change) => set({ columns: { ...form.columns, [column.name]: { ...choice, ...change } } })}
            />
          );
        })}
      </fieldset>
      {states.column && (
        <fieldset className="flex flex-col gap-2">
          <legend className="mb-2 text-body-sm-medium text-primary">The states "{states.column.name}" names</legend>
          {states.column.values === null && (
            <p role="alert" className="text-body-sm-regular text-danger-primary">
              This column has too many different values to be the states of a project: send it to a field instead.
            </p>
          )}
          {states.column.values !== null && states.lacking.length === 0 && (
            <p className="text-body-sm-regular text-secondary">The project has every one of them already.</p>
          )}
          {states.lacking.map((value) => (
            <SelectField<string>
              key={value.value}
              label={`New state "${value.value}"`}
              size="md"
              hint={`${value.rows.toLocaleString()} rows. The group says what the state means to Plane: its boards, and what counts as done.`}
              value={form.groups[value.value] ?? value.group}
              onValueChange={(group) => set({ groups: { ...form.groups, [value.value]: group ?? value.group } })}
              options={reading.groups.map((group) => ({ value: group, label: GROUP_WORDS[group] ?? group }))}
            />
          ))}
        </fieldset>
      )}
      <SelectField<string>
        label="A row is found again by"
        size="md"
        hint={
          form.foundBy === NO_COLUMN
            ? "Importing this table again, or a later file of it, makes every row a new work item."
            : "A later file of this table then updates the work item of each row it finds again, instead of making it twice. No two rows may share it."
        }
        value={form.foundBy}
        onValueChange={(value) => set({ foundBy: value ?? NO_COLUMN })}
        options={[
          { value: NO_COLUMN, label: "Nothing: every import makes new work items" },
          ...reading.columns.map((column) => ({ value: column.name, label: column.name })),
        ]}
      />
    </StructureDialog>
  );
}

/** "Import a table", on a project's Hooks page: a CSV file (or the zip it was exported in) as a new table. */
export function ImportTableButton({
  workspaceSlug,
  projectId,
  projectName,
  onDone,
}: {
  workspaceSlug: string;
  projectId: string;
  projectName: string;
  /** After anything was made or imported: the page reads its hooks again. */
  onDone: () => void;
}) {
  const [busy, setBusy] = useState(false);
  const [opened, setOpened] = useState<{ file: TTeamosCsvFile; reading: TTeamosCsvReading } | null>(null);
  const run = useTableRun(workspaceSlug, projectId, onDone);

  const read = async (chosen: File) => {
    setBusy(true);
    try {
      const file = await fileOf(chosen);
      setOpened({ file, reading: await tablesService.readTable(workspaceSlug, projectId, file) });
    } catch (failure) {
      setToast({ type: "error", title: "Not read", message: toTeamosError(failure).message });
    } finally {
      setBusy(false);
    }
  };
  const choice = useFileChoice("A CSV file to import as a table", (chosen) => void read(chosen));

  const submit = async (plan: TTeamosCsvPlan) => {
    if (!opened) return;
    const made = await tablesService.setUpTable(workspaceSlug, projectId, opened.file, plan);
    onDone();
    // The form closes on its own once this returns; the rows go on in their own dialog.
    void run.start(made.hook, opened.file);
  };

  return (
    <>
      {choice.element}
      <Button
        variant="secondary"
        size="sm"
        stretch="auto"
        label="Import a table"
        aria-label="Import a table from a CSV file"
        loading={busy}
        disabled={run.running}
        onClick={choice.open}
      />
      <TableDialog
        projectName={projectName}
        reading={opened?.reading ?? null}
        onClose={() => setOpened(null)}
        onSubmit={submit}
      />
      {run.dialog}
    </>
  );
}

/** "Import a file", on a hook's page: a later file of the hook's table, through the mapping the hook keeps. */
export function ImportFileButton({
  workspaceSlug,
  projectId,
  hook,
  onDone,
}: {
  workspaceSlug: string;
  projectId: string;
  hook: TTeamosHook;
  onDone: () => void;
}) {
  const [busy, setBusy] = useState(false);
  const run = useTableRun(workspaceSlug, projectId, onDone);

  const send = async (chosen: File) => {
    setBusy(true);
    try {
      const file = await fileOf(chosen);
      setBusy(false);
      await run.start(hook, file);
    } catch (failure) {
      setToast({ type: "error", title: "Not imported", message: toTeamosError(failure).message });
    } finally {
      setBusy(false);
    }
  };
  const choice = useFileChoice(`A CSV file to import through the hook ${hook.name}`, (chosen) => void send(chosen));

  return (
    <>
      {choice.element}
      <Button
        variant="secondary"
        size="sm"
        stretch="auto"
        label="Import a file"
        aria-label={`Import a CSV file through the hook ${hook.name}`}
        loading={busy}
        disabled={run.running}
        onClick={choice.open}
      />
      {run.dialog}
    </>
  );
}
