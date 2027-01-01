/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { useState } from "react";
import useSWR from "swr";
import { Button } from "@makeplane/propel/components/button";
import { Collapsible } from "@makeplane/propel/components/collapsible";
import { InputField } from "@makeplane/propel/components/input-field";
import { SelectField } from "@makeplane/propel/components/select-field";
import { plural } from "@/teamos/components/format";
import { StructureTable, cell } from "@/teamos/components/structure/common";
import { toTeamosError } from "@/teamos/services/api.service";
import { kpisService } from "@/teamos/services/kpis.service";
import type { TTeamosKpi, TTeamosKpiFigure, TTeamosKpiMeasureFields, TTeamosKpiMeasurePreview } from "@/teamos/types";
import { MarkBadge } from "./common";

type TCondition = { on: string; how: "is" | "contains"; value: string };
/** What the builder holds while it is typed: numbers as text, and a project of "" for a goal marked by hand. */
export type TMeasureDraft = {
  projectId: string;
  who: string;
  where: TCondition[];
  dated: string;
  figure: TTeamosKpiFigure;
  direction: "at_least" | "at_most";
  met: string;
  exceeded: string;
  match: TCondition;
  field: string;
  start: string;
  end: string;
};

const NO_CONDITION: TCondition = { on: "state", how: "is", value: "" };
export const BY_HAND: TMeasureDraft = {
  projectId: "",
  who: "assignee",
  where: [],
  dated: "due",
  figure: "on_time",
  direction: "at_least",
  met: "90",
  exceeded: "",
  match: { on: "label", how: "is", value: "" },
  field: "",
  start: "",
  end: "",
};

/** The draft of a goal as it is saved. */
export function draftOf(kpi?: TTeamosKpi): TMeasureDraft {
  const m = kpi?.measure;
  if (!kpi || !m || !kpi.project) return BY_HAND;
  return {
    projectId: kpi.project.id,
    who: m.who,
    where: m.where,
    dated: m.dated,
    figure: m.figure,
    direction: m.direction,
    met: String(m.met),
    exceeded: m.exceeded == null ? "" : String(m.exceeded),
    match: m.match ?? BY_HAND.match,
    field: m.field ?? "",
    start: m.start ?? "",
    end: m.end ?? "",
  };
}

const number = (text: string) => (text.trim() === "" ? null : Number(text));

/** What is sent for a draft: the project and the measure, or nulls for a goal marked by hand. */
export function measureOf(draft: TMeasureDraft) {
  if (!draft.projectId) return { project_id: null, measure: null };
  return {
    project_id: draft.projectId,
    measure: {
      who: draft.who,
      where: draft.where,
      dated: draft.dated,
      figure: draft.figure,
      direction: draft.direction,
      met: number(draft.met),
      exceeded: number(draft.exceeded),
      ...(draft.figure === "matching" ? { match: draft.match } : {}),
      ...(draft.figure === "average" ? { field: draft.field } : {}),
      ...(TIMES.has(draft.figure) ? { start: draft.start, end: draft.end } : {}),
    },
  };
}

const asField = (list: { key: string; label: string }[]) => list.map((f) => ({ value: f.key, label: f.label }));
/** The figures that are a time between two date-time fields; the figure is also the unit. */
const TIMES = new Set<TTeamosKpiFigure>(["hours", "minutes"]);
const HOWS = [
  { value: "is" as const, label: "is" },
  { value: "contains" as const, label: "contains" },
];
const options = (words: Record<string, string> = {}) =>
  Object.entries(words).map(([value, label]) => ({ value, label }));

const asChoices = (words: string[] = []) => words.map((label) => ({ value: label, label }));

/** The values a condition can be chosen from, or null when its value is typed. */
function choicesOf(fields: TTeamosKpiMeasureFields, on: string) {
  if (on === "state") return options(fields.state_groups);
  if (on === "label") return asChoices(fields.labels);
  if (on === "module") return asChoices(fields.modules);
  const field = (fields.fields ?? []).find((f) => `field:${f.key}` === on);
  return field?.type === "choice" ? asChoices(field.options) : null;
}

/** One condition: a state group, a label, a module or a field of the project is, or contains, a value. */
function Condition({
  name,
  fields,
  value,
  onChange,
  onRemove,
}: {
  name: string;
  fields: TTeamosKpiMeasureFields;
  value: TCondition;
  onChange: (next: TCondition) => void;
  onRemove?: () => void;
}) {
  const choices = choicesOf(fields, value.on);
  const pick = value.how === "is" && choices != null;
  return (
    <div className="flex flex-wrap items-end gap-2">
      <div className="w-44">
        <SelectField<string>
          aria-label={`${name}: what is looked at`}
          size="md"
          value={value.on}
          onValueChange={(on) => on && onChange({ on, how: on === "state" ? "is" : value.how, value: "" })}
          options={[
            { value: "state", label: "State" },
            { value: "label", label: "Label" },
            { value: "module", label: "Module" },
            ...(fields.fields ?? []).map((f) => ({ value: `field:${f.key}`, label: f.label })),
          ]}
        />
      </div>
      <div className="w-32">
        <SelectField<"is" | "contains">
          aria-label={`${name}: is or contains`}
          size="md"
          value={value.how}
          disabled={value.on === "state"}
          onValueChange={(how) => how && onChange({ ...value, how })}
          options={HOWS}
        />
      </div>
      <div className="w-52">
        {pick ? (
          <SelectField<string>
            aria-label={`${name}: the value`}
            size="md"
            placeholder="Choose"
            value={value.value}
            onValueChange={(next) => next && onChange({ ...value, value: next })}
            options={choices}
          />
        ) : (
          <InputField
            size="md"
            orientation="vertical"
            name={`${name}-value`}
            aria-label={`${name}: the value`}
            value={value.value}
            onChange={(event) => onChange({ ...value, value: event.target.value })}
          />
        )}
      </div>
      {onRemove && (
        <Button
          variant="ghost"
          size="sm"
          stretch="auto"
          label="Remove"
          aria-label={`Remove ${name}`}
          onClick={onRemove}
        />
      )}
    </div>
  );
}

type TSet = (change: Partial<TMeasureDraft>) => void;
type TParts = { fields: TTeamosKpiMeasureFields; draft: TMeasureDraft; set: TSet };

/** What a figure asks beside itself: what matches, the number averaged, or the two moments a time runs between. */
function FigureFields({ fields, draft, set }: TParts) {
  const all = fields.fields ?? [];
  const numbers = all.filter((f) => f.type === "number");
  const moments = all.filter((f) => f.type === "datetime");
  return (
    <>
      {draft.figure === "matching" && (
        <div className="flex flex-col gap-2">
          <p className="text-body-sm-medium text-primary">Matching</p>
          <Condition name="Matching" fields={fields} value={draft.match} onChange={(match) => set({ match })} />
        </div>
      )}
      {draft.figure === "average" && (
        <SelectField<string>
          label="Average of"
          size="md"
          placeholder={numbers.length ? "Choose a number field" : "This project has no number field"}
          value={draft.field}
          onValueChange={(field) => field && set({ field })}
          options={asField(numbers)}
        />
      )}
      {TIMES.has(draft.figure) && (
        <div className="flex flex-wrap gap-3">
          <div className="w-56">
            <SelectField<string>
              label="From"
              size="md"
              placeholder={moments.length ? "Choose" : "No date and time field"}
              value={draft.start}
              onValueChange={(start) => start && set({ start })}
              options={asField(moments)}
            />
          </div>
          <div className="w-56">
            <SelectField<string>
              label="To"
              size="md"
              placeholder={moments.length ? "Choose" : "No date and time field"}
              value={draft.end}
              onValueChange={(end) => end && set({ end })}
              options={asField(moments)}
            />
          </div>
        </div>
      )}
    </>
  );
}

/** Where the result earns each mark, in words nobody has to work out: "Met when the result is at most 15 minutes",
 * "Exceeded when the result is at most 6 minutes", and a line that spells out all three marks. */
function Targets({ draft, set, unit }: { draft: TMeasureDraft; set: TSet; unit: string }) {
  const most = draft.direction === "at_most";
  const how = most ? "at most" : "at least";
  const of = (value: string) => `${value}${unit === "%" ? "%" : unit ? ` ${unit}` : ""}`;
  const side = most ? "or less" : "or more";
  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap items-end gap-3">
        <div className="w-56">
          <SelectField<"at_least" | "at_most">
            label="Met when the result is"
            size="md"
            value={draft.direction}
            onValueChange={(direction) => direction && set({ direction })}
            options={[
              { value: "at_least", label: "at least (higher is better)" },
              { value: "at_most", label: "at most (lower is better)" },
            ]}
          />
        </div>
        <div className="w-28">
          <InputField
            size="md"
            orientation="vertical"
            type="number"
            name="met"
            aria-label={`Met when the result is ${how}${unit ? `, in ${unit}` : ""}`}
            value={draft.met}
            onChange={(event) => set({ met: event.target.value })}
          />
        </div>
        {unit && <p className="pb-2 text-body-sm-regular text-tertiary">{unit}</p>}
      </div>
      <div className="flex flex-wrap items-end gap-3">
        <div className="w-72">
          <InputField
            size="md"
            orientation="vertical"
            type="number"
            name="exceeded"
            label={`Exceeded when the result is ${how}`}
            placeholder="Leave empty for no Exceeded mark"
            value={draft.exceeded}
            onChange={(event) => set({ exceeded: event.target.value })}
          />
        </div>
        {unit && <p className="pb-2 text-body-sm-regular text-tertiary">{unit}</p>}
      </div>
      {draft.met !== "" && (
        <p className="text-body-xs-regular text-tertiary">
          Not met: {most ? "more" : "less"} than {of(draft.met)} · Met: {of(draft.met)} {side}
          {draft.exceeded !== "" && ` · Exceeded: ${of(draft.exceeded)} ${side}`}
        </p>
      )}
    </div>
  );
}

/** The rest of a measure: which work items and the date that puts one in a quarter. */
function MoreOptions({ fields, draft, set }: TParts) {
  const dates = (fields.fields ?? []).filter((f) => f.type === "date" || f.type === "datetime");
  return (
    <div className="flex flex-col gap-3 pt-2">
      <div className="flex flex-col gap-2">
        <p className="text-body-sm-medium text-primary">Only work items where</p>
        {draft.where.length === 0 && (
          <p className="text-body-xs-regular text-tertiary">
            Every work item of the project counts, except the cancelled ones.
          </p>
        )}
        {draft.where.map((condition, n) => (
          <Condition
            // eslint-disable-next-line react/no-array-index-key
            key={n}
            name={`Condition ${n + 1}`}
            fields={fields}
            value={condition}
            onChange={(next) => set({ where: draft.where.map((c, i) => (i === n ? next : c)) })}
            onRemove={() => set({ where: draft.where.filter((_, i) => i !== n) })}
          />
        ))}
        {draft.where.length < 5 && (
          <div>
            <Button
              variant="secondary"
              size="sm"
              stretch="auto"
              label="Add a condition"
              onClick={() => set({ where: [...draft.where, NO_CONDITION] })}
            />
          </div>
        )}
      </div>
      <SelectField<string>
        label="Dated by"
        size="md"
        value={draft.dated}
        onValueChange={(dated) => dated && set({ dated })}
        options={[
          ...options(fields.dates),
          ...dates.map((f) => ({ value: `field:${f.key}`, label: `The field ${f.label}` })),
        ]}
      />
    </div>
  );
}

/** What a measure counts this quarter, person by person. */
function Preview({ preview }: { preview: TTeamosKpiMeasurePreview }) {
  return (
    <div className="flex flex-col gap-2">
      <p role="status" className="text-body-sm-regular text-secondary">
        {preview.label}: {plural(preview.counted, "work item")} counted
        {preview.unmatched > 0 &&
          `; ${preview.unmatched} of them ${preview.unmatched === 1 ? "names" : "name"} nobody in the org chart, and ${preview.unmatched === 1 ? "is" : "are"} counted for nobody`}
        .
      </p>
      <StructureTable head={["Person", "Figure", "Mark"]} empty="Nothing to count for anyone this quarter.">
        {preview.rows.map((row) => (
          <tr key={row.id}>
            <td className={cell}>{row.full_name}</td>
            <td className={cell}>{row.figure}</td>
            <td className={cell}>
              <MarkBadge mark={row.mark} words={preview.marks} />
            </td>
          </tr>
        ))}
      </StructureTable>
    </div>
  );
}

/** How an individual goal is marked: by hand, or automatically from the work items of a project. Automatic asks
 * three things: what is counted, who a work item counts for and where the result is met or exceeded. "More options"
 * holds the rest: which work items and the date that puts one in a quarter. Preview counts
 * this quarter, person by person, before anything is saved. */
export function MeasureBuilder({
  workspaceSlug,
  draft,
  onChange,
}: {
  workspaceSlug: string;
  draft: TMeasureDraft;
  onChange: (next: TMeasureDraft) => void;
}) {
  const { data: fields, error } = useSWR(
    `TEAMOS_KPI_MEASURE_FIELDS_${workspaceSlug}_${draft.projectId}`,
    () => kpisService.measureFields(workspaceSlug, draft.projectId),
    { revalidateOnFocus: false }
  );
  const [preview, setPreview] = useState<TTeamosKpiMeasurePreview | null>(null);
  const [refused, setRefused] = useState("");
  const [counting, setCounting] = useState(false);
  // Conditions, the date and "exceeded at" are tucked away unless this goal uses them.
  const [more, setMore] = useState<boolean | null>(null);
  const custom = draft.where.length > 0 || draft.dated !== "due";
  const set = (change: Partial<TMeasureDraft>) => {
    setPreview(null);
    setRefused("");
    onChange({ ...draft, ...change });
  };
  const count = async () => {
    setCounting(true);
    setRefused("");
    try {
      setPreview(await kpisService.measurePreview(workspaceSlug, draft.projectId, measureOf(draft).measure ?? {}));
    } catch (failure) {
      setPreview(null);
      setRefused(toTeamosError(failure).message);
    }
    setCounting(false);
  };

  const named = (fields?.fields ?? []).filter((f) => f.type === "text" || f.type === "person");
  const percent = ["completed", "on_time", "matching"].includes(draft.figure);
  const unit = percent ? "%" : TIMES.has(draft.figure) ? draft.figure : "";

  return (
    <fieldset className="flex flex-col gap-3">
      <legend className="mb-1 text-body-sm-medium text-primary">How it is marked</legend>
      <SelectField<string>
        aria-label="How it is marked"
        size="md"
        value={draft.projectId}
        onValueChange={(value) => value != null && set({ ...BY_HAND, projectId: value })}
        options={[
          { value: "", label: "By hand, by the line manager" },
          ...(fields?.projects ?? []).map((p) => ({ value: p.id, label: `Automatically, from ${p.name}` })),
        ]}
      />
      {error && (
        <p role="alert" className="text-body-sm-regular text-danger-primary">
          The projects could not be read: {toTeamosError(error).message}
        </p>
      )}
      {draft.projectId && fields?.figures && (
        <>
          <SelectField<TTeamosKpiFigure>
            label="Count"
            size="md"
            value={draft.figure}
            onValueChange={(figure) => figure && set({ figure })}
            options={Object.entries(fields.figures).map(([value, label]) => ({
              value: value as TTeamosKpiFigure,
              label,
            }))}
          />
          <FigureFields fields={fields} draft={draft} set={set} />
          <SelectField<string>
            label="Counts for"
            size="md"
            value={draft.who}
            onValueChange={(who) => who && set({ who })}
            options={[
              { value: "assignee", label: "The assignee" },
              ...named.map((f) => ({ value: `field:${f.key}`, label: `The field ${f.label}` })),
              { value: "everyone", label: "Everyone with this goal (a team figure)" },
            ]}
          />
          <Targets draft={draft} set={set} unit={unit} />
          <Collapsible open={more ?? custom} onOpenChange={(isOpen) => setMore(isOpen)} trigger="More options" hug>
            <MoreOptions fields={fields} draft={draft} set={set} />
          </Collapsible>
          <div className="flex flex-wrap items-center gap-3">
            <Button
              variant="secondary"
              size="sm"
              stretch="auto"
              label="Preview"
              loading={counting}
              onClick={() => void count()}
            />
            {refused && (
              <p role="alert" className="text-body-sm-regular text-danger-primary">
                {refused}
              </p>
            )}
          </div>
          {preview && <Preview preview={preview} />}
        </>
      )}
    </fieldset>
  );
}
