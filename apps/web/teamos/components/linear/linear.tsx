/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

/**
 * "Import from Linear" in Plane's project settings (after Hooks): a Linear API key, the team it reads, a preview
 * that keeps nothing, and the import, which runs in the background while the page says how it goes. The key stays
 * in this page's memory while it is open, so a preview and the import after it need it typed once; the server keeps
 * it only while a run works. A project tied to a team by its first import has "Untie", which asks first.
 */

import { useState } from "react";
import useSWR from "swr";
import { Badge } from "@makeplane/propel/components/badge";
import { Button } from "@makeplane/propel/components/button";
import { CheckboxField } from "@makeplane/propel/components/checkbox-field";
import { InputField } from "@makeplane/propel/components/input-field";
import { SelectField } from "@makeplane/propel/components/select-field";
import { setToast } from "@plane/blocks/toast";
import { renderFormattedDate, renderFormattedTime } from "@plane/utils";
import { PageError } from "@/teamos/components/page-error";
import { StructureDialog, StructureTable, cell, plural } from "@/teamos/components/structure/common";
import { toTeamosError } from "@/teamos/services/api.service";
import { TeamosLinearService } from "@/teamos/services/linear.service";
import type { TTeamosLinearImport, TTeamosLinearRun, TTeamosLinearTeam } from "@/teamos/types";

const linearService = new TeamosLinearService();
const POLL_MS = 3000;

const when = (at: string) => `${renderFormattedDate(at)} ${renderFormattedTime(at)}`;

/** What Linear calls each list that is read, as the page says it. */
const READ_LABELS: [string, string][] = [
  ["issues", "work items"],
  ["cycles", "cycles"],
  ["projects", "modules"],
  ["labels", "labels"],
  ["comments", "comments"],
  ["documents", "pages"],
];

const counts = (found: Record<string, number>) =>
  Object.entries(found)
    .filter(([, n]) => n)
    .map(([name, n]) => `${n} ${name}`)
    .join(", ");

/** "Would add" for a preview, "Added" for an import. */
function resultWords(run: TTeamosLinearRun): { label: string; value: string }[] {
  if (!run.result) return [];
  const read = READ_LABELS.filter(([key]) => run.result?.read[key])
    .map(([key, label]) => `${run.result?.read[key]} ${label}`)
    .join(", ");
  return [
    { label: "In Linear", value: read || "Nothing" },
    { label: run.preview ? "Would add" : "Added", value: counts(run.result.added) || "Nothing" },
    { label: run.preview ? "Would change" : "Changed", value: counts(run.result.changed) || "Nothing" },
  ];
}

function RunResult({ run }: { run: TTeamosLinearRun }) {
  const title = run.preview ? "The preview" : "The import";
  return (
    <section
      aria-labelledby="teamos-linear-last"
      className="flex flex-col gap-3 rounded-md border border-subtle bg-layer-1 p-4"
    >
      <div className="flex flex-wrap items-center gap-2">
        <h3 id="teamos-linear-last" className="text-body-sm-medium text-primary">
          {title} of {when(run.created_at)}
        </h3>
        {run.status === "failed" ? (
          <Badge variant="danger" size="sm" label="Failed" />
        ) : run.preview ? (
          <Badge variant="info" size="sm" label="Nothing was kept" />
        ) : (
          <Badge variant="success" size="sm" label="Done" />
        )}
      </div>
      {run.error && (
        <p role="alert" className="text-body-sm-regular text-danger-primary">
          {run.error}
        </p>
      )}
      {run.result && (
        <dl className="grid grid-cols-[max-content_1fr] gap-x-4 gap-y-1 text-body-sm-regular">
          {resultWords(run).map((row) => (
            <div key={row.label} className="contents">
              <dt className="text-tertiary">{row.label}</dt>
              <dd className="text-primary">{row.value}</dd>
            </div>
          ))}
        </dl>
      )}
      {run.result && run.result.notes.length > 0 && (
        <div className="flex flex-col gap-1">
          <p className="text-body-sm-medium text-primary">Notes</p>
          <ul className="list-disc pl-5 text-body-sm-regular text-secondary">
            {run.result.notes.map((note) => (
              <li key={note}>{note}</li>
            ))}
          </ul>
          {run.result.more_notes > 0 && (
            <p className="text-body-xs-regular text-tertiary">And {plural(run.result.more_notes, "more note")}.</p>
          )}
        </div>
      )}
    </section>
  );
}

function Working({ run, project }: { run: TTeamosLinearRun; project: string }) {
  return (
    <section
      aria-live="polite"
      aria-labelledby="teamos-linear-working"
      className="flex flex-col gap-2 rounded-md border border-subtle bg-layer-1 p-4"
    >
      <div className="flex flex-wrap items-center gap-2">
        <h3 id="teamos-linear-working" className="text-body-sm-medium text-primary">
          {run.preview ? "Previewing" : "Importing"} {run.team.name} ({run.team.key})
        </h3>
        <Badge variant="info" size="sm" label={run.status === "queued" ? "Waiting to start" : "Working"} />
      </div>
      <p className="text-body-sm-regular text-secondary">
        {run.stage || "Waiting for Plane's worker to take it"}… A large team takes a few minutes. You can leave this
        page: {run.preview ? "the preview" : "the import"} goes on, and its result is here when you come back.
        {!run.preview && ` Nothing shows in ${project} until all of it is in.`}
      </p>
    </section>
  );
}

function ImportForm({
  data,
  workspaceSlug,
  projectId,
  started,
}: {
  data: TTeamosLinearImport;
  workspaceSlug: string;
  projectId: string;
  started: () => Promise<unknown>;
}) {
  const [key, setKey] = useState("");
  const [teams, setTeams] = useState<TTeamosLinearTeam[] | null>(null);
  const [teamId, setTeamId] = useState("");
  const [overwrite, setOverwrite] = useState(false);
  const [busy, setBusy] = useState<"teams" | "preview" | "import" | null>(null);
  const [refusal, setRefusal] = useState<string | null>(null);

  const findTeams = async () => {
    setBusy("teams");
    setRefusal(null);
    try {
      const found = (await linearService.teams(workspaceSlug, projectId, key)).teams;
      setTeams(found);
      const tied = found.find((team) => team.id === data.team?.id);
      setTeamId(tied?.id ?? (found.length === 1 ? found[0].id : ""));
      if (found.length === 0) setRefusal("The API key reads no Linear team.");
      else if (data.team && !tied)
        setRefusal(
          `The API key does not read the team this project is tied to${data.team.name ? `, ${data.team.name}` : ""}: use a key of someone in that team.`
        );
    } catch (failure) {
      setTeams(null);
      setRefusal(toTeamosError(failure).message);
    }
    setBusy(null);
  };

  const start = async (preview: boolean) => {
    setBusy(preview ? "preview" : "import");
    setRefusal(null);
    try {
      await linearService.start(workspaceSlug, projectId, { key, team_id: teamId, preview, overwrite });
      await started();
    } catch (failure) {
      setRefusal(toTeamosError(failure).message);
    }
    setBusy(null);
  };

  const offered = data.team ? (teams ?? []).filter((team) => team.id === data.team?.id) : (teams ?? []);
  const ready = !!key.trim() && !!teamId && busy === null;

  return (
    <form
      className="flex max-w-3xl flex-col gap-4"
      onSubmit={(event) => {
        event.preventDefault();
        if (!teams) void findTeams();
      }}
    >
      <div className="flex items-end gap-2">
        <InputField
          size="md"
          orientation="vertical"
          type="password"
          autoComplete="off"
          name="linear_key"
          label="Linear API key"
          placeholder="lin_api_…"
          hint="Make one in Linear: Settings, Security & access, Personal API keys. Read access is enough. It is used for this import and not kept."
          value={key}
          onChange={(event) => {
            setKey(event.target.value);
            setTeams(null);
            setTeamId("");
          }}
        />
        <Button
          variant="secondary"
          size="md"
          stretch="auto"
          label={busy === "teams" ? "Asking Linear…" : "Find its teams"}
          disabled={!key.trim() || busy !== null}
          onClick={() => void findTeams()}
        />
      </div>
      {teams && offered.length > 0 && (
        <>
          <SelectField<string>
            label="Team"
            size="md"
            hint={
              data.team
                ? "The project is tied to this team by its first import."
                : `Its work items, cycles and projects come into ${data.project.name}, which is tied to the team from then on.`
            }
            value={teamId}
            onValueChange={(value) => setTeamId(value ?? "")}
            options={offered.map((team) => ({ value: team.id, label: `${team.name} (${team.key})` }))}
          />
          <CheckboxField
            size="md"
            label="Take Linear's version everywhere"
            description="Off: a work item, comment or page edited here after Linear's last edit keeps what it has here. On: Linear's replaces it. Only matters when importing again."
            checked={overwrite}
            onCheckedChange={(checked) => setOverwrite(checked)}
          />
          <div className="flex flex-wrap gap-2">
            <Button
              variant="secondary"
              size="md"
              stretch="auto"
              label={busy === "preview" ? "Starting…" : "Preview"}
              disabled={!ready}
              onClick={() => void start(true)}
            />
            <Button
              variant="primary"
              size="md"
              stretch="auto"
              label={busy === "import" ? "Starting…" : data.team ? "Import again" : "Import"}
              disabled={!ready}
              onClick={() => void start(false)}
            />
          </div>
        </>
      )}
      {refusal && (
        <p role="alert" className="text-body-sm-regular text-danger-primary">
          {refusal}
        </p>
      )}
    </form>
  );
}

export function TeamosLinearImport({ workspaceSlug, projectId }: { workspaceSlug: string; projectId: string }) {
  const { data, error, mutate } = useSWR(
    workspaceSlug && projectId ? `TEAMOS_LINEAR_${workspaceSlug}_${projectId}` : null,
    () => linearService.state(workspaceSlug, projectId),
    // While a run waits or works, ask again every few seconds.
    { refreshInterval: (latest) => (latest?.active ? POLL_MS : 0) }
  );
  const [untying, setUntying] = useState(false);

  if (error) return <PageError error={error} />;
  if (!data) return <p className="text-body-sm-regular text-tertiary">Loading the import…</p>;
  const last = data.runs.at(0);
  const team = data.team?.name ? `${data.team.name} (${data.team.key})` : null;

  // A refusal is thrown to the dialog, which shows the reason and stays open. The page is read again without
  // waiting, so the dialog closes with the team's name still in its title.
  const untie = async () => {
    const answer = await linearService.untie(workspaceSlug, projectId);
    setToast({ type: "success", title: answer.message });
    void mutate();
  };

  return (
    <section aria-labelledby="teamos-linear" className="flex flex-col gap-5">
      <div className="flex max-w-3xl flex-col gap-1">
        <h2 id="teamos-linear" className="text-body-md-medium text-primary">
          Import from Linear
        </h2>
        <p className="text-body-sm-regular text-secondary">
          Nobody is notified. Importing again adds what is new and brings what changed in Linear; nothing is ever
          deleted here because it is gone there.
        </p>
        {data.team ? (
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
            <p className="text-body-sm-regular text-secondary">
              This project is tied to the Linear team{" "}
              <span className="text-body-sm-medium text-primary">{team ?? "of its first import"}</span>.
            </p>
            {/* Not while a run waits or works: it would tie the project again. */}
            {!data.active && (
              <Button variant="secondary" size="sm" stretch="auto" label="Untie" onClick={() => setUntying(true)} />
            )}
          </div>
        ) : (
          data.work_items > 0 && (
            <p className="text-body-sm-regular text-secondary">
              The project has {plural(data.work_items, "work item")} already. They stay; an issue of Linear whose number
              one of them has gets the next free number, and the preview says which.
            </p>
          )
        )}
      </div>

      {data.other_import ? (
        <p role="alert" className="text-body-sm-regular text-danger-primary">
          This project holds an import from another system, so a Linear team cannot come into it. Import into a project
          of its own.
        </p>
      ) : data.active ? (
        <Working run={data.active} project={data.project.name} />
      ) : (
        <ImportForm data={data} workspaceSlug={workspaceSlug} projectId={projectId} started={() => mutate()} />
      )}

      {last && <RunResult run={last} />}

      {data.runs.length > 1 && (
        <section aria-labelledby="teamos-linear-runs" className="flex flex-col gap-2">
          <h3 id="teamos-linear-runs" className="text-body-sm-medium text-primary">
            Earlier
          </h3>
          <StructureTable head={["When", "What", "Team", "By", "Result"]} empty="No earlier imports.">
            {data.runs.slice(1).map((run) => (
              <tr key={run.id}>
                <td className={`${cell} whitespace-nowrap`}>{when(run.created_at)}</td>
                <td className={cell}>{run.preview ? "Preview" : "Import"}</td>
                <td className={cell}>
                  {run.team.name} ({run.team.key})
                </td>
                <td className={cell}>{run.started_by ?? "Someone who left"}</td>
                <td className={cell}>
                  {run.status === "failed"
                    ? `Failed: ${run.error ?? "no reason was kept"}`
                    : `${run.preview ? "Would add" : "Added"} ${counts(run.result?.added ?? {}) || "nothing"}`}
                </td>
              </tr>
            ))}
          </StructureTable>
        </section>
      )}

      <StructureDialog
        open={untying}
        title={`Untie ${data.project.name} from ${team ?? "its Linear team"}?`}
        submitLabel="Untie the project"
        onClose={() => setUntying(false)}
        onSubmit={untie}
      >
        <p className="text-body-sm-regular text-secondary">
          Everything the import made stays in {data.project.name} as it is: work items, cycles, modules, comments and
          pages. Nothing is deleted.
        </p>
        <p className="text-body-sm-regular text-secondary">
          After this, the team can be imported into another project, which gets its own copy: delete what you no longer
          want here yourself. Another Linear team can also be imported into {data.project.name}. Importing the same team
          here again ties the project again, and finds what is here.
        </p>
      </StructureDialog>
    </section>
  );
}
