/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { Button } from "@makeplane/propel/components/button";
import { InputField } from "@makeplane/propel/components/input-field";
import { SelectField } from "@makeplane/propel/components/select-field";
import type {
  TTeamosConditionHow,
  TTeamosDashboardChoices,
  TTeamosWidgetCondition,
  TTeamosWidgetField,
} from "@/teamos/types";

/** As widget_fields.py has them: how many conditions a widget takes, and which of them compare with a value. */
const MAX = 10;
const DAYS = new Set<TTeamosConditionHow>(["within", "beyond"]);
const VALUED = new Set<TTeamosConditionHow>(["is", "is_not", "contains", ...DAYS]);
const YES_NO = [
  { value: "yes", label: "Yes" },
  { value: "no", label: "No" },
];

/** The values a condition is chosen from (a choice field's options, a checkbox's yes and no), or null when its
 * value is typed. */
function valuesOf(field: TTeamosWidgetField | undefined, how: TTeamosConditionHow) {
  if (how === "contains") return null;
  if (field?.type === "choice") return field.options.map((label) => ({ value: label, label }));
  return field?.type === "checkbox" ? YES_NO : null;
}

/** How a condition is asked, in words, with its value: "is Declined", "is in the next 30 days". */
const asked = (how: string, condition: TTeamosWidgetCondition) =>
  DAYS.has(condition.how)
    ? how.replace("(days)", `${condition.value} ${condition.value === "1" ? "day" : "days"}`)
    : [how, VALUED.has(condition.how) ? condition.value : ""].filter(Boolean).join(" ");

/** A widget's conditions in words: "Outcome is Declined", "Location has a value". */
export function describeConditions(where: TTeamosWidgetCondition[], choices: TTeamosDashboardChoices): string[] {
  return where.map((condition) => {
    const label = choices.fields.find((f) => f.key === condition.field)?.label ?? condition.field;
    const how = choices.hows.find((h) => h.id === condition.how)?.label ?? condition.how;
    return `${label} ${asked(how, condition)}`;
  });
}

function Condition({
  name,
  condition,
  choices,
  onChange,
  onRemove,
}: {
  name: string;
  condition: TTeamosWidgetCondition;
  choices: TTeamosDashboardChoices;
  onChange: (next: TTeamosWidgetCondition) => void;
  onRemove: () => void;
}) {
  const field = choices.fields.find((f) => f.key === condition.field);
  const hows = field?.hows ?? [condition.how];
  const values = valuesOf(field, condition.how);
  return (
    <div className="flex flex-wrap items-end gap-2">
      <SelectField<string>
        aria-label={`${name}: the field`}
        width="fit"
        size="md"
        value={condition.field}
        onValueChange={(key) => {
          const next = choices.fields.find((f) => f.key === key);
          if (next)
            onChange({
              field: next.key,
              how: next.hows.includes(condition.how) ? condition.how : (next.hows[0] ?? "any"),
              value: "",
            });
        }}
        options={[
          ...choices.fields.map((f) => ({ value: f.key, label: f.label })),
          // A field the dashboard no longer offers stays readable, by its key.
          ...(field ? [] : [{ value: condition.field, label: condition.field }]),
        ]}
      />
      <SelectField<TTeamosConditionHow>
        aria-label={`${name}: how it is asked`}
        width="fit"
        size="md"
        value={condition.how}
        onValueChange={(how) => how && onChange({ ...condition, how, value: VALUED.has(how) ? condition.value : "" })}
        options={choices.hows.filter((h) => hows.includes(h.id)).map((h) => ({ value: h.id, label: h.label }))}
      />
      {VALUED.has(condition.how) &&
        (values ? (
          <SelectField<string>
            aria-label={`${name}: the value`}
            width="fit"
            size="md"
            placeholder="Choose"
            value={condition.value}
            onValueChange={(value) => value && onChange({ ...condition, value })}
            options={values}
          />
        ) : (
          <div className={DAYS.has(condition.how) ? "w-20" : "w-52"}>
            <InputField
              size="md"
              orientation="vertical"
              inputMode={DAYS.has(condition.how) ? "numeric" : undefined}
              name={`${name}-value`}
              aria-label={`${name}: the value`}
              value={condition.value}
              onChange={(event) => onChange({ ...condition, value: event.target.value })}
            />
          </div>
        ))}
      <Button
        variant="ghost"
        size="sm"
        stretch="auto"
        label="Remove"
        aria-label={`Remove ${name}`}
        onClick={onRemove}
      />
    </div>
  );
}

/** The conditions of a widget on the company's own fields, the state and the labels: only the work items that
 * meet them all, or one of them, are counted. Nothing is shown for a dashboard with nothing to ask of. */
export function Conditions({
  where,
  match,
  choices,
  onMatch,
  onChange,
}: {
  where: TTeamosWidgetCondition[];
  match: "all" | "any";
  choices: TTeamosDashboardChoices;
  onMatch: (match: "all" | "any") => void;
  onChange: (where: TTeamosWidgetCondition[]) => void;
}) {
  const first = choices.fields[0];
  if (!first && !where.length) return null;
  return (
    <fieldset className="flex flex-col gap-2">
      <legend className="mb-1 text-body-sm-medium text-primary">Only where</legend>
      {where.map((condition, n) => (
        <Condition
          // eslint-disable-next-line react/no-array-index-key
          key={n}
          name={`Condition ${n + 1}`}
          condition={condition}
          choices={choices}
          onChange={(next) => onChange(where.map((c, i) => (i === n ? next : c)))}
          onRemove={() => onChange(where.filter((_, i) => i !== n))}
        />
      ))}
      {where.length > 1 && (
        <SelectField<"all" | "any">
          aria-label="How many of the conditions"
          width="fit"
          size="md"
          value={match}
          onValueChange={(value) => value && onMatch(value)}
          options={choices.matches.map((m) => ({ value: m.id, label: m.label }))}
        />
      )}
      {where.length < MAX && first && (
        <div>
          <Button
            variant="secondary"
            size="sm"
            stretch="auto"
            label="Add a condition"
            onClick={() => onChange([...where, { field: first.key, how: first.hows[0] ?? "any", value: "" }])}
          />
        </div>
      )}
    </fieldset>
  );
}
