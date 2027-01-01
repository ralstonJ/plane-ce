/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { InputField } from "@makeplane/propel/components/input-field";
import type { TTeamosWeekDay, TTeamosWorkingWeek } from "@/teamos/types";

/** The days, Monday first, as workspace_settings.DAYS: the key, its letter on the button, its name. */
const WEEK_DAYS: [TTeamosWeekDay, string, string][] = [
  ["mon", "M", "Monday"],
  ["tue", "T", "Tuesday"],
  ["wed", "W", "Wednesday"],
  ["thu", "T", "Thursday"],
  ["fri", "F", "Friday"],
  ["sat", "S", "Saturday"],
  ["sun", "S", "Sunday"],
];

/** What is wrong with the week, or nothing; the server checks the same (workspace_settings.clean_week). */
function weekProblem(week: TTeamosWorkingWeek) {
  if (week.days.length === 0) return "Pick at least one working day.";
  if (!week.start || !week.end) return "Type a start and an end time.";
  if (week.end <= week.start) return "The working day ends after it starts.";
  return undefined;
}

/** The working week's editor: a button per day, and the hours on one line. */
export function WorkingWeekField({
  label,
  value,
  disabled,
  onChange,
}: {
  label: string;
  value: TTeamosWorkingWeek;
  disabled: boolean;
  onChange: (week: TTeamosWorkingWeek) => void;
}) {
  const chosen = new Set(value.days);
  const toggle = (day: TTeamosWeekDay) =>
    onChange({
      ...value,
      // Kept Monday first, as the server stores them, so an unchanged week compares equal.
      days: WEEK_DAYS.map(([d]) => d).filter((d) => (d === day) !== chosen.has(d)),
    });
  const problem = weekProblem(value);
  return (
    <fieldset className="flex flex-col gap-2">
      <legend className="mb-1.5 text-body-xs-medium text-primary">
        {label}
        <span className="text-danger-primary"> *</span>
      </legend>
      <div className="flex gap-1.5" role="group" aria-label="Working days">
        {WEEK_DAYS.map(([day, letter, name]) => {
          const on = chosen.has(day);
          return (
            <button
              key={day}
              type="button"
              title={name}
              aria-label={name}
              aria-pressed={on}
              disabled={disabled}
              onClick={() => toggle(day)}
              className={`h-9 min-w-0 flex-1 rounded-md border text-body-sm-medium transition-colors disabled:cursor-not-allowed disabled:opacity-60 ${
                on
                  ? "border-transparent bg-accent-primary text-on-color"
                  : "border-subtle text-secondary hover:bg-layer-transparent-hover"
              }`}
            >
              {letter}
            </button>
          );
        })}
      </div>
      <div className="flex items-center gap-2">
        <div className="min-w-0 flex-1">
          <InputField
            size="lg"
            orientation="vertical"
            type="time"
            aria-label="Starts at"
            value={value.start}
            disabled={disabled}
            onChange={(event) => onChange({ ...value, start: event.target.value })}
          />
        </div>
        <span className="text-body-sm-regular text-secondary">to</span>
        <div className="min-w-0 flex-1">
          <InputField
            size="lg"
            orientation="vertical"
            type="time"
            aria-label="Ends at"
            value={value.end}
            disabled={disabled}
            onChange={(event) => onChange({ ...value, end: event.target.value })}
          />
        </div>
      </div>
      {problem && (
        <p role="alert" className="text-body-xs-regular text-danger-primary">
          {problem}
        </p>
      )}
    </fieldset>
  );
}
