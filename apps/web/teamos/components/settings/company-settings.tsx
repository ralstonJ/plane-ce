/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { useState } from "react";
import { useParams } from "react-router";
import useSWR from "swr";
import { SelectField } from "@makeplane/propel/components/select-field";
import { setToast } from "@plane/blocks/toast";
import { WorkingWeekField } from "./working-week";
import { adminService } from "@/teamos/services/admin.service";
import { toTeamosError } from "@/teamos/services/api.service";
import type { TTeamosWorkingWeek } from "@/teamos/types";

/** The settings this section shows; the Admin page's Settings tab leaves them out. */
export const COMPANY_KEYS = ["industry", "working_week"];

/**
 * The state of "Company" on Plane's General workspace settings page: the industry and the working days and hours
 * (workspace_settings.py), first given on God mode's Create workspace form. Plane's page holds it, so its own
 * "Update workspace" saves them too: `save()` first, and Plane's update only when it answers true. Read by every
 * member; changed only by an admin of the workspace (the server refuses anyone else), each change in the audit trail.
 */
export function useTeamosCompanySettings() {
  const { workspaceSlug } = useParams();
  const slug = workspaceSlug?.toString() ?? "";
  const read = useSWR(slug ? ["TEAMOS_SETTINGS", slug] : null, () => adminService.settings(slug), {
    revalidateOnFocus: false,
  });
  const [industry, setIndustry] = useState<string | null>(null);
  const [week, setWeek] = useState<TTeamosWorkingWeek | null>(null);
  const [error, setError] = useState<string | null>(null);

  const data = read.data;
  const industrySetting = data?.settings.find((setting) => setting.key === "industry");
  const weekSetting = data?.settings.find((setting) => setting.key === "working_week");
  const savedIndustry = industrySetting ? String(industrySetting.value) : "";
  const savedWeek = weekSetting?.value as TTeamosWorkingWeek | undefined;
  const shownIndustry = industry ?? savedIndustry;
  const shownWeek = week ?? savedWeek;
  const changes: Record<string, string | TTeamosWorkingWeek> = {};
  if (industrySetting && shownIndustry !== savedIndustry) changes.industry = shownIndustry;
  if (shownWeek && JSON.stringify(shownWeek) !== JSON.stringify(savedWeek)) changes.working_week = shownWeek;
  const changed = Object.keys(changes).length > 0;

  /** Saves what changed. True when there was nothing to save or it was saved; false, with the reason on the page and
   * in a toast, when the server refused it. */
  const save = async (): Promise<boolean> => {
    // Required: a workspace made before it was asked has none yet, and picks one before it saves.
    if (industrySetting && shownIndustry === "") {
      const reason = "Industry: pick one from the list.";
      setError(reason);
      setToast({ type: "error", title: "The company settings were not saved.", message: reason });
      return false;
    }
    if (!changed) return true;
    setError(null);
    try {
      const answer = await adminService.saveSettings(slug, changes);
      await read.mutate(answer, { revalidate: false });
      setIndustry(null);
      setWeek(null);
      return true;
    } catch (failure) {
      const reason = toTeamosError(failure).message;
      setError(reason);
      setToast({ type: "error", title: "The company settings were not saved.", message: reason });
      return false;
    }
  };

  return {
    read,
    industrySetting,
    weekSetting,
    shownIndustry,
    shownWeek,
    setIndustry,
    setWeek,
    error,
    save,
  };
}

/** The fields, under Plane's workspace details and above its "Update workspace", which saves them. */
export function TeamosCompanySettings({ company }: { company: ReturnType<typeof useTeamosCompanySettings> }) {
  const { read, industrySetting, weekSetting, shownIndustry, shownWeek, setIndustry, setWeek } = company;
  if (read.error)
    return (
      <p role="alert" className="text-body-sm-regular text-danger-primary">
        The company settings could not be read: {toTeamosError(read.error).message}
      </p>
    );
  if (!industrySetting || !weekSetting || !shownWeek) return null;

  return (
    <section aria-label="Company" className="grid w-full grid-cols-1 items-start gap-8 pt-2 xl:grid-cols-2">
      <SelectField<string>
        label={industrySetting.label}
        size="lg"
        required
        placeholder="Pick the industry"
        value={shownIndustry || null}
        disabled={!industrySetting.editable}
        onValueChange={(picked) => setIndustry(picked ?? "")}
        options={industrySetting.choices}
      />
      <WorkingWeekField
        label={weekSetting.label}
        value={shownWeek}
        disabled={!weekSetting.editable}
        onChange={setWeek}
      />
      {company.error && (
        <p role="alert" className="text-body-sm-regular text-danger-primary xl:col-span-2">
          {company.error}
        </p>
      )}
    </section>
  );
}
