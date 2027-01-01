/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { useEffect, useState } from "react";
import { useParams, useRouter, useSearchParams } from "next/navigation";
import useSWR, { useSWRConfig } from "swr";
import { Button } from "@makeplane/propel/components/button";
import { SelectField } from "@makeplane/propel/components/select-field";
import { Tab, Tabs, TabsList, TabsPanel } from "@makeplane/propel/components/tabs";
import { PageHead } from "@/components/core/page-title";
import { attempt } from "@/teamos/components/kpis/common";
import { KpiGoals } from "@/teamos/components/kpis/goals";
import { KpiRoles } from "@/teamos/components/kpis/roles";
import { KpiScores } from "@/teamos/components/kpis/scores";
import { ExportButton, ImportButton } from "@/teamos/components/setup-file";
import { toTeamosError } from "@/teamos/services/api.service";
import { setupFileService } from "@/teamos/services/setup-file.service";
import { goalsKey, kpisKey, kpisService } from "@/teamos/services/kpis.service";
import type { TTeamosKpiLibrary } from "@/teamos/types";

const PARTS = [
  ["goals", "Goals"],
  ["roles", "Role forms"],
  ["results", "Performance"],
] as const;
type TPart = (typeof PARTS)[number][0];
const isPart = (value: string | null): value is TPart => PARTS.some(([part]) => part === value);

/**
 * /:workspaceSlug/teamos/kpis: goals in three levels. Goals: each company goal, its department goals and their
 * individual goals (?goal= opens a company goal). Role forms: each role's individual goals, with weights that
 * total 100%; only for those who see everyone's goals (the instance admin, an admin of the workspace). Performance
 * (?part=results): a person's marks of a quarter: Not met, Met or Exceeded, by hand or from work items.
 * ?part= opens a tab and ?person= a person's results. Every quarter has its own goals of roles and people: the
 * quarter chosen at the top is the one every tab shows, the next one included, so its goals are set before it
 * begins. A quarter that has ended is read, not changed.
 */
export default function TeamosKpisPage() {
  const { workspaceSlug } = useParams();
  const slug = workspaceSlug?.toString() ?? "";
  const router = useRouter();
  const searchParams = useSearchParams();
  const asked = searchParams.get("part");
  const personId = searchParams.get("person") ?? "";
  const goalId = searchParams.get("goal") ?? "";
  const {
    data: library,
    error,
    mutate,
  } = useSWR(slug ? kpisKey(slug) : null, () => kpisService.library(slug), {
    revalidateOnFocus: false,
  });
  const { mutate: refresh } = useSWRConfig();
  const [copying, setCopying] = useState(false);
  // As the page closes, goals are read for the quarter today is in again (the work item pages read them too).
  useEffect(() => () => kpisService.show(null), []);
  const choose = async (value: string) => {
    const [year, quarter] = value.split("-").map(Number);
    const today = library?.today;
    kpisService.show(today && today.year === year && today.quarter === quarter ? null : { year, quarter });
    await mutate();
    await refresh(goalsKey(slug));
  };
  const copy = async (shown: TTeamosKpiLibrary) => {
    setCopying(true);
    try {
      const next = await attempt(
        () => kpisService.copy(slug),
        `Copied the goals of ${shown.quarter.copy_from?.label ?? "the quarter before"} into ${shown.quarter.label}.`
      );
      if (!next) return;
      await mutate(next, { revalidate: false });
      await refresh(goalsKey(slug));
    } finally {
      setCopying(false);
    }
  };
  const shown = library?.quarter;
  // Role forms is for those who see everyone's goals: anyone else has Goals and Performance, their own.
  const parts = PARTS.filter(([value]) => value !== "roles" || library?.sees_everyone);
  // "scores" was the Performance tab's first name: links kept from before still open it.
  const wanted: TPart = isPart(asked) ? asked : asked === "scores" ? "results" : "goals";
  const part: TPart = parts.some(([value]) => value === wanted) ? wanted : "goals";
  const open = (next: TPart, person = personId) =>
    router.push(`/${slug}/teamos/kpis/?part=${next}${person ? `&person=${person}` : ""}`);

  return (
    <>
      <PageHead title="KPIs" />
      <div className="flex size-full flex-col gap-6 overflow-y-auto p-6">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div className="flex flex-wrap items-center gap-3">
            <h1 className="text-h4-semibold text-primary">KPIs</h1>
            {library && shown && (
              <div className="w-56">
                <SelectField<string>
                  aria-label="Quarter"
                  size="md"
                  value={`${shown.year}-${shown.quarter}`}
                  onValueChange={(value) => value && void choose(value)}
                  options={library.quarters.map((q) => ({
                    value: `${q.year}-${q.quarter}`,
                    label: `${q.label}${q.when === "now" ? " · this quarter" : q.when === "ahead" ? " · next" : ""}`,
                  }))}
                />
              </div>
            )}
          </div>
          {library?.can_edit_goals && (
            <div className="flex flex-wrap gap-2">
              <ExportButton
                what="the goals"
                fileName="goals"
                onExport={() => setupFileService.ofWorkspace(slug, "kpis")}
              />
              <ImportButton
                what="goals"
                onImport={(file) => setupFileService.intoWorkspace(slug, "kpis", file)}
                onDone={() => void mutate()}
              />
            </div>
          )}
        </div>
        {!library && error && (
          <p role="alert" className="text-body-sm-regular text-danger-primary">
            The goals could not be read: {toTeamosError(error).message}
          </p>
        )}
        {!library && !error && <p className="text-body-sm-regular text-tertiary">Reading the goals…</p>}
        {library && shown && (shown.copy_from || shown.when !== "now") && (
          <div className="flex flex-col gap-2">
            <div className="flex flex-wrap items-end gap-3">
              {shown.copy_from && (
                <Button
                  variant={shown.goals ? "secondary" : "primary"}
                  size="md"
                  stretch="auto"
                  label={`Copy the goals of ${shown.copy_from.label}`}
                  loading={copying}
                  onClick={() => void copy(library)}
                />
              )}
            </div>
            <p className="max-w-2xl text-body-sm-regular text-tertiary">
              {shown.when === "past" &&
                `${shown.label} has ended: its goals for roles and people are kept as they were. Marks can still be given.`}
              {shown.when === "ahead" &&
                `${shown.label} has not begun: set its goals for roles and people now. They are marked once it begins.`}
              {shown.when !== "past" &&
                shown.copy_from &&
                ` Copying brings each role's and person's goals with their weights, where ${shown.label} has none for them yet.`}
            </p>
          </div>
        )}
        {library && (
          <Tabs
            variant="underline"
            value={part}
            onValueChange={(value) => {
              if (typeof value === "string" && isPart(value)) open(value);
            }}
          >
            <TabsList>
              {parts.map(([value, label]) => (
                <Tab key={value} value={value} label={label} />
              ))}
            </TabsList>
            <TabsPanel value="goals">
              <div className="pt-4">
                {part === "goals" && (
                  <KpiGoals
                    workspaceSlug={slug}
                    library={library}
                    goalId={goalId}
                    onChanged={(next) => void mutate(next, { revalidate: false })}
                    onOpen={(id) => router.push(`/${slug}/teamos/kpis/?part=goals${id ? `&goal=${id}` : ""}`)}
                  />
                )}
              </div>
            </TabsPanel>
            <TabsPanel value="results">
              <div className="pt-4">
                {part === "results" && (
                  <KpiScores
                    workspaceSlug={slug}
                    library={library}
                    personId={personId}
                    onPerson={(id) => open("results", id)}
                    onChanged={(next) => void mutate(next, { revalidate: false })}
                  />
                )}
              </div>
            </TabsPanel>
            {library.sees_everyone && (
              <TabsPanel value="roles">
                <div className="pt-4">
                  <KpiRoles
                    workspaceSlug={slug}
                    library={library}
                    onChanged={(next) => void mutate(next, { revalidate: false })}
                  />
                </div>
              </TabsPanel>
            )}
          </Tabs>
        )}
      </div>
    </>
  );
}
