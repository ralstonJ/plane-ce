/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { useState } from "react";
import useSWR from "swr";
import { API_BASE_URL } from "@plane/constants";
import { ComboboxField } from "@makeplane/propel/components/combobox-field";
import { InputField } from "@makeplane/propel/components/input-field";
import { SelectField } from "@makeplane/propel/components/select-field";

/** GET /api/teamos/instances/company-choices/ (company.choices on the server), with God mode's session. */
type TCompanyChoices = { timezones: string[]; industries: string[] };

const CHOICES_URL = `${API_BASE_URL}/api/teamos/instances/company-choices/`;

async function readChoices(): Promise<TCompanyChoices> {
  const response = await fetch(CHOICES_URL, { credentials: "include" });
  if (!response.ok) throw new Error(`${response.status}: ${response.statusText}`);
  return (await response.json()) as TCompanyChoices;
}

type TDay = "mon" | "tue" | "wed" | "thu" | "fri" | "sat" | "sun";
type TWeek = { days: TDay[]; start: string; end: string };

/** The key, its letter on the button, its name; as the web app's WorkingWeekField. */
const DAYS: [TDay, string, string][] = [
  ["mon", "M", "Monday"],
  ["tue", "T", "Tuesday"],
  ["wed", "W", "Wednesday"],
  ["thu", "T", "Thursday"],
  ["fri", "F", "Friday"],
  ["sat", "S", "Saturday"],
  ["sun", "S", "Sunday"],
];

/** The setting's default (workspace_settings.SETTINGS["working_week"]). */
const DEFAULT_WEEK: TWeek = { days: ["mon", "tue", "wed", "thu", "fri"], start: "09:00", end: "18:00" };

/** What is wrong with the week, before it is sent; the server checks the same (workspace_settings.clean_week). */
export function weekProblem(week: TWeek): string | undefined {
  if (week.days.length === 0) return "Pick at least one working day.";
  if (!/^\d\d:\d\d$/.test(week.start) || !/^\d\d:\d\d$/.test(week.end)) return "Type a start and an end time.";
  if (week.end <= week.start) return "The working day ends after it starts.";
  return undefined;
}

/** What the Create workspace request carries besides Plane's fields: Plane's own time zone, and ours (company.py). */
export type TTeamosCompanyPayload = {
  timezone?: string;
  teamos_company?: { industry: string; working_week: TWeek };
};

/**
 * The company's time zone, industry and working days and hours, for God mode's Create workspace form,
 * where the workspace's name is first set. Plane's form keeps the state here and sends `payload` with its own
 * fields; the server checks it before the workspace is made and saves it after (company.py).
 */
export function useTeamosCompanyFields() {
  const { data: choices, error } = useSWR("TEAMOS_COMPANY_CHOICES", readChoices, { revalidateOnFocus: false });
  // The browser's own time zone to start with, the one the instance admin's computer is set to.
  const [timezone, setTimezone] = useState(() => Intl.DateTimeFormat().resolvedOptions().timeZone ?? "");
  const [industry, setIndustry] = useState("");
  const [week, setWeek] = useState<TWeek>(DEFAULT_WEEK);
  const problem = weekProblem(week);
  const payload: TTeamosCompanyPayload = {
    // Only one Plane knows; until the list is read, Plane's own default (UTC) stays.
    ...(timezone && choices?.timezones.includes(timezone) ? { timezone } : {}),
    // Both are required (company.py); without the lists they are left to the General settings page.
    ...(choices ? { teamos_company: { industry, working_week: week } } : {}),
  };
  // Create workspace waits for these: an industry, a time zone Plane knows, and a working week that passes. Without
  // the lists (they could not be read) it does not wait, and they are set later on the General settings page.
  const ready = !choices || (industry !== "" && choices.timezones.includes(timezone) && !problem);
  return {
    ready,
    choices,
    error,
    timezone,
    setTimezone,
    industry,
    setIndustry,
    week,
    setWeek,
    problem,
    payload,
  };
}

/** The fields of useTeamosCompanyFields(), under Plane's own on the Create workspace form. */
export function TeamosCompanyFields({ company }: { company: ReturnType<typeof useTeamosCompanyFields> }) {
  const { choices, error, timezone, setTimezone, industry, setIndustry, week, setWeek, problem } = company;
  const toggle = (day: TDay) =>
    setWeek((now: TWeek) => {
      const chosen = new Set(now.days);
      return { ...now, days: DAYS.map(([d]) => d).filter((d) => (d === day) !== chosen.has(d)) };
    });

  return (
    <div className="grid w-full max-w-4xl grid-cols-1 items-start gap-x-10 gap-y-6 lg:grid-cols-2">
      <h3 className="text-body-md-medium text-primary lg:col-span-2">Company</h3>
      {error && (
        <p role="alert" className="text-body-xs-regular text-danger-primary lg:col-span-2">
          The lists of time zones and industries could not be read: {error.message}. They can be set later in the
          workspace&apos;s General settings.
        </p>
      )}
      <div className="flex flex-col gap-6">
        {choices && (
          <>
            <ComboboxField<string>
              label="Time zone"
              hint="Starts at this computer's time zone; pick the one the company works in."
              size="md"
              required
              items={choices.timezones}
              value={timezone || null}
              onValueChange={(picked) => setTimezone(picked ?? "")}
              placeholder="Pick the time zone"
              searchLabel="Search time zones"
              empty="No time zone matches."
            />
            <SelectField<string>
              label="Industry"
              size="md"
              required
              placeholder="Pick the industry"
              value={industry || null}
              onValueChange={(picked) => setIndustry(picked ?? "")}
              options={choices.industries.map((choice) => ({ value: choice, label: choice }))}
            />
          </>
        )}
      </div>
      <fieldset className="flex flex-col gap-2">
        <legend className="mb-1.5 text-body-xs-medium text-primary">
          Working days and hours<span className="text-danger-primary"> *</span>
        </legend>
        <div className="flex gap-1.5" role="group" aria-label="Working days">
          {DAYS.map(([day, letter, name]) => {
            const on = week.days.includes(day);
            return (
              <button
                key={day}
                type="button"
                title={name}
                aria-label={name}
                aria-pressed={on}
                onClick={() => toggle(day)}
                className={`h-9 min-w-0 flex-1 rounded-md border text-body-sm-medium transition-colors ${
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
              size="md"
              orientation="vertical"
              type="time"
              aria-label="Starts at"
              value={week.start}
              onChange={(event) => setWeek((now: TWeek) => ({ ...now, start: event.target.value }))}
            />
          </div>
          <span className="text-body-sm-regular text-secondary">to</span>
          <div className="min-w-0 flex-1">
            <InputField
              size="md"
              orientation="vertical"
              type="time"
              aria-label="Ends at"
              value={week.end}
              onChange={(event) => setWeek((now: TWeek) => ({ ...now, end: event.target.value }))}
            />
          </div>
        </div>
        {problem && (
          <p role="alert" className="text-body-xs-regular text-danger-primary">
            {problem}
          </p>
        )}
      </fieldset>
    </div>
  );
}
