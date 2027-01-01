/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import type { ReactNode } from "react";
import { Button } from "@makeplane/propel/components/button";
import { CheckboxField } from "@makeplane/propel/components/checkbox-field";
import { InputField } from "@makeplane/propel/components/input-field";
import { SelectField } from "@makeplane/propel/components/select-field";
import type {
  TTeamosChecklistColumn,
  TTeamosChecklistRow,
  TTeamosDashboardChoices,
  TTeamosWidgetConfig,
  TTeamosWidgetPart,
} from "@/teamos/types";

/** The settings of a widget kind that are not one choice of a list (widgets.PARTS): a Number's target, a
 * checklist's rows and columns, and a list's columns. */

/** As widget_checks.py and widget_lists.py have them. */
const MAX_ROWS = 20;
const MAX_COLUMNS = 8;
const MAX_LIST_COLUMNS = 6;
const OUTSTANDING = "plane:outstanding";
const NO_DATE = "none";

type TPartProps = {
  config: TTeamosWidgetConfig;
  choices: TTeamosDashboardChoices;
  setConfig: (change: Partial<TTeamosWidgetConfig>) => void;
};

const isDate = (type: string) => type === "date" || type === "datetime";
const ownFields = (choices: TTeamosDashboardChoices) => choices.fields.filter((f) => !f.key.startsWith("plane:"));

function Group({ legend, children }: { legend: string; children: ReactNode }) {
  return (
    <fieldset className="flex flex-col gap-2">
      <legend className="mb-1 text-body-sm-medium text-primary">{legend}</legend>
      {children}
    </fieldset>
  );
}

function RemoveButton({ what, onClick }: { what: string; onClick: () => void }) {
  return (
    <Button
      variant="ghost"
      size="sm"
      stretch="auto"
      label="Remove"
      aria-label={`Remove ${what.toLowerCase()}`}
      onClick={onClick}
    />
  );
}

/** What the rows can be counted by: no value, each option of their fields, and with a date beside one, how near
 * that date is. */
function marksOf(rows: TTeamosChecklistRow[], choices: TTeamosDashboardChoices) {
  const options = new Map<string, string>();
  for (const row of rows)
    for (const label of choices.fields.find((f) => f.key === row.field)?.options ?? [])
      if (!options.has(label.toLowerCase())) options.set(label.toLowerCase(), label);
  const dated = rows.some((row) => row.date);
  return [
    ...choices.marks.filter((mark) => mark.id === "none"),
    ...[...options.values()].map((label) => ({ id: `is:${label}`, label })),
    ...choices.marks.filter((mark) => mark.id !== "none" && dated),
  ];
}

function Marks({
  rows,
  counts,
  choices,
  onChange,
}: {
  rows: TTeamosChecklistRow[];
  counts: string[];
  choices: TTeamosDashboardChoices;
  onChange: (counts: string[]) => void;
}) {
  return (
    <div className="flex flex-wrap gap-x-4 gap-y-2">
      {marksOf(rows, choices).map((mark) => (
        <CheckboxField
          key={mark.id}
          size="md"
          label={mark.label}
          checked={counts.includes(mark.id)}
          onCheckedChange={(on) =>
            onChange(on === true ? [...counts, mark.id] : counts.filter((given) => given !== mark.id))
          }
        />
      ))}
    </div>
  );
}

/** The choice fields looked at, a row each, with the date field beside it when it has one. */
function Rows({
  rows,
  choices,
  onChange,
}: {
  rows: TTeamosChecklistRow[];
  choices: TTeamosDashboardChoices;
  onChange: (rows: TTeamosChecklistRow[]) => void;
}) {
  const fields = ownFields(choices).filter((f) => f.type === "choice");
  const dates = ownFields(choices).filter((f) => isDate(f.type));
  const free = fields.filter((f) => !rows.some((row) => row.field === f.key));
  if (!fields.length) return <p className="text-body-xs-regular text-tertiary">This project has no choice field.</p>;
  return (
    <>
      {rows.map((row, n) => (
        <div key={row.field} className="flex flex-wrap items-end gap-2">
          <SelectField<string>
            aria-label={`Row ${n + 1}: the field`}
            width="fit"
            size="md"
            value={row.field}
            onValueChange={(field) => field && onChange(rows.map((r, i) => (i === n ? { field, date: "" } : r)))}
            options={[
              ...fields
                .filter((f) => f.key === row.field || free.includes(f))
                .map((f) => ({ value: f.key, label: f.label })),
              // A field the dashboard no longer offers stays readable, by its key.
              ...(fields.some((f) => f.key === row.field) ? [] : [{ value: row.field, label: row.field }]),
            ]}
          />
          <SelectField<string>
            aria-label={`Row ${n + 1}: its date`}
            width="fit"
            size="md"
            value={row.date || NO_DATE}
            onValueChange={(date) =>
              onChange(rows.map((r, i) => (i === n ? { ...r, date: !date || date === NO_DATE ? "" : date } : r)))
            }
            options={[{ value: NO_DATE, label: "No date" }, ...dates.map((f) => ({ value: f.key, label: f.label }))]}
          />
          <RemoveButton what={`Row ${n + 1}`} onClick={() => onChange(rows.filter((_, i) => i !== n))} />
        </div>
      ))}
      {rows.length < MAX_ROWS && free.length > 0 && (
        <div>
          <Button
            variant="secondary"
            size="sm"
            stretch="auto"
            label="Add a row"
            onClick={() => onChange([...rows, { field: free[0].key, date: "" }])}
          />
        </div>
      )}
    </>
  );
}

function ChecklistPart({ config, choices, setConfig }: TPartProps) {
  const rows = (config.rows ?? []) as TTeamosChecklistRow[];
  const columns = (config.columns ?? []) as TTeamosChecklistColumn[];
  const change = (n: number, next: Partial<TTeamosChecklistColumn>) =>
    setConfig({ columns: columns.map((c, i) => (i === n ? { ...c, ...next } : c)) });
  return (
    <>
      <Group legend="Rows">
        <Rows rows={rows} choices={choices} onChange={(next) => setConfig({ rows: next })} />
      </Group>
      <Group legend="Columns">
        <p className="text-body-xs-regular text-tertiary">None added: one for each value.</p>
        {columns.map((column, n) => (
          <div
            // eslint-disable-next-line react/no-array-index-key
            key={n}
            role="group"
            aria-label={`Column ${n + 1}`}
            className="flex flex-col gap-2 border-l-2 border-subtle pl-3"
          >
            <div className="flex items-end gap-2">
              <InputField
                size="md"
                orientation="vertical"
                name={`column-${n + 1}`}
                label="Label"
                maxLength={40}
                value={column.label}
                onChange={(event) => change(n, { label: event.target.value })}
              />
              <RemoveButton
                what={`Column ${n + 1}`}
                onClick={() => setConfig({ columns: columns.filter((_, i) => i !== n) })}
              />
            </div>
            <Marks rows={rows} counts={column.counts} choices={choices} onChange={(counts) => change(n, { counts })} />
          </div>
        ))}
        {columns.length < MAX_COLUMNS && rows.length > 0 && (
          <div>
            <Button
              variant="secondary"
              size="sm"
              stretch="auto"
              label="Add a column"
              onClick={() => setConfig({ columns: [...columns, { label: "", counts: [] }] })}
            />
          </div>
        )}
      </Group>
    </>
  );
}

function ListPart({ config, choices, setConfig }: TPartProps) {
  const columns = (config.columns ?? []) as string[];
  const outstanding = (config.outstanding ?? null) as { rows: TTeamosChecklistRow[]; counts: string[] } | null;
  const looksAt = outstanding ?? { rows: [], counts: [] };
  const offered = [
    ...choices.list_columns.map((c) => ({ value: c.key, label: c.label })),
    ...ownFields(choices).map((f) => ({ value: f.key, label: f.label })),
  ];
  const free = offered.filter((o) => !columns.includes(o.value));
  return (
    <>
      <Group legend="Columns">
        {columns.map((column, n) => (
          <div key={column} className="flex items-end gap-2">
            <SelectField<string>
              aria-label={`Column ${n + 1}`}
              width="fit"
              size="md"
              value={column}
              onValueChange={(next) => next && setConfig({ columns: columns.map((c, i) => (i === n ? next : c)) })}
              options={[
                ...offered.filter((o) => o.value === column || free.includes(o)),
                ...(offered.some((o) => o.value === column) ? [] : [{ value: column, label: column }]),
              ]}
            />
            <RemoveButton
              what={`Column ${n + 1}`}
              onClick={() => setConfig({ columns: columns.filter((_, i) => i !== n) })}
            />
          </div>
        ))}
        {columns.length < MAX_LIST_COLUMNS && free.length > 0 && (
          <div>
            <Button
              variant="secondary"
              size="sm"
              stretch="auto"
              label="Add a column"
              onClick={() => setConfig({ columns: [...columns, free[0].value] })}
            />
          </div>
        )}
      </Group>
      {columns.includes(OUTSTANDING) && (
        <Group legend="Outstanding">
          <Rows
            rows={looksAt.rows}
            choices={choices}
            onChange={(rows) => setConfig({ outstanding: { ...looksAt, rows } })}
          />
          {looksAt.rows.length > 0 && (
            <>
              <p className="text-body-xs-regular text-tertiary">A field is outstanding when it has:</p>
              <Marks
                rows={looksAt.rows}
                counts={looksAt.counts}
                choices={choices}
                onChange={(counts) => setConfig({ outstanding: { ...looksAt, counts } })}
              />
            </>
          )}
        </Group>
      )}
    </>
  );
}

function TargetPart({ config, setConfig }: TPartProps) {
  if (config.measure === "average_time" || config.measure === "total_time") return null;
  return (
    <div className="w-52">
      <InputField
        size="md"
        orientation="vertical"
        name="target"
        label="Target"
        inputMode="numeric"
        placeholder="None"
        value={config.target == null ? "" : String(config.target)}
        onChange={(event) => {
          const digits = event.target.value.replace(/\D/g, "");
          setConfig({ target: digits ? Number(digits) : null });
        }}
      />
    </div>
  );
}

const PARTS: Record<TTeamosWidgetPart, (props: TPartProps) => ReactNode> = {
  target: TargetPart,
  checklist: ChecklistPart,
  columns: ListPart,
};

/** The forms of a kind's parts, in its order. */
export function KindParts({ parts, ...props }: TPartProps & { parts: TTeamosWidgetPart[] }) {
  return (
    <>
      {parts.map((part) => {
        const Part = PARTS[part];
        return Part ? <Part key={part} {...props} /> : null;
      })}
    </>
  );
}
