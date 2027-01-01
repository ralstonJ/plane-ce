/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { useRef, useState } from "react";
import { Button } from "@makeplane/propel/components/button";
import { setToast } from "@plane/blocks/toast";
import { Detail } from "@/teamos/components/dashboards/goal-progress";
import { toTeamosError } from "@/teamos/services/api.service";
import type { TTeamosSetupFile, TTeamosSetupResult } from "@/teamos/types";

const KIND_WORDS: Record<string, string> = {
  departments: "Departments",
  levels: "Levels",
  roles: "Roles",
  company_goals: "Company goals",
  department_goals: "Department goals",
  goals: "Goals of a role",
  projects: "Projects",
  states: "States",
  fields: "Fields",
  templates: "Templates",
  dashboards: "Dashboards",
  hooks: "Hooks",
};

/** "Export" saves what the page shows as a JSON file (no work item, no person, no secret). */
export function ExportButton({
  what,
  fileName,
  size = "sm",
  onExport,
}: {
  /** What is exported, for the button's name: "the templates". */
  what: string;
  /** The file's name, without ".json". */
  fileName: string;
  size?: "sm" | "md";
  onExport: () => Promise<TTeamosSetupFile>;
}) {
  const [busy, setBusy] = useState(false);
  const run = async () => {
    setBusy(true);
    try {
      const file = await onExport();
      const url = URL.createObjectURL(new Blob([JSON.stringify(file, null, 2)], { type: "application/json" }));
      const link = document.createElement("a");
      link.href = url;
      link.download = `${fileName}.json`;
      link.click();
      URL.revokeObjectURL(url);
    } catch (error) {
      setToast({ type: "error", title: "Not exported", message: toTeamosError(error).message });
    } finally {
      setBusy(false);
    }
  };
  return (
    <Button
      variant="secondary"
      size={size}
      stretch="auto"
      label="Export"
      aria-label={`Export ${what}`}
      loading={busy}
      onClick={() => void run()}
    />
  );
}

/** "Import" reads such a file and adds what the page lacks; then it says what it made, what was there already
 * and what it left out, with the reason. */
export function ImportButton({
  what,
  size = "sm",
  onImport,
  onDone,
}: {
  what: string;
  size?: "sm" | "md";
  onImport: (file: TTeamosSetupFile) => Promise<TTeamosSetupResult>;
  /** After an import that made something: the page reads again. */
  onDone: () => void;
}) {
  const input = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<TTeamosSetupResult | null>(null);
  const run = async (chosen: File) => {
    setBusy(true);
    try {
      let file: TTeamosSetupFile;
      try {
        file = JSON.parse(await chosen.text()) as TTeamosSetupFile;
      } catch {
        throw new Error(`"${chosen.name}" is not a JSON file: choose a file that Export saved.`);
      }
      const answer = await onImport(file);
      setResult(answer);
      if (Object.values(answer.made).some((n) => n > 0)) onDone();
    } catch (error) {
      setToast({ type: "error", title: "Not imported", message: toTeamosError(error).message });
    } finally {
      setBusy(false);
    }
  };
  return (
    <>
      <input
        ref={input}
        type="file"
        accept="application/json,.json"
        className="hidden"
        aria-label={`A file to import ${what} from`}
        onChange={(event) => {
          const chosen = event.target.files?.[0];
          event.target.value = ""; // the same file can be chosen again
          if (chosen) void run(chosen);
        }}
      />
      <Button
        variant="secondary"
        size={size}
        stretch="auto"
        label="Import"
        aria-label={`Import ${what}`}
        loading={busy}
        onClick={() => input.current?.click()}
      />
      {result && (
        <Detail title="Imported" onClose={() => setResult(null)}>
          <ul className="flex flex-col gap-1">
            {Object.keys(result.made).map((kind) => (
              <li key={kind} className="text-body-sm-regular text-primary">
                {KIND_WORDS[kind] ?? kind}: {result.made[kind]} added, {result.already[kind] ?? 0} already there
              </li>
            ))}
          </ul>
          {result.notes.length > 0 && (
            <ul aria-label="Notes" className="flex list-disc flex-col gap-1 pl-5">
              {result.notes.map((note) => (
                <li key={note} className="text-body-sm-regular text-secondary">
                  {note}
                </li>
              ))}
            </ul>
          )}
        </Detail>
      )}
    </>
  );
}
