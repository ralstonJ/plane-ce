/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { useEffect, useState } from "react";
import useSWR from "swr";
import { CheckboxField } from "@makeplane/propel/components/checkbox-field";
import { InputField } from "@makeplane/propel/components/input-field";
import { RadioGroupField, RadioGroupFieldOption } from "@makeplane/propel/components/radio-group-field";
import { SelectField } from "@makeplane/propel/components/select-field";
import { TextAreaField } from "@makeplane/propel/components/text-area-field";
import { StructureDialog } from "@/teamos/components/structure/common";
import { GROUP_LABELS, PRIORITY_LABELS, plural } from "@/teamos/components/format";
import { dashboardsService } from "@/teamos/services/dashboards.service";
import type {
  TTeamosDashboard,
  TTeamosDashboardChoices,
  TTeamosDashboardInput,
  TTeamosDashboardProject,
  TTeamosSharing,
  TTeamosWidget,
  TTeamosWidgetConfig,
  TTeamosWidgetFilters,
  TTeamosWidgetInput,
  TTeamosWidgetKind,
  TTeamosMeasure,
} from "@/teamos/types";
import {
  BarRowsView,
  BarView,
  CountView,
  GoalsView,
  KpiPeopleView,
  KpiScoreView,
  KpiScorecardView,
  LeaderboardView,
  LineView,
  ListView,
  MEASURE_WORDS,
  ModulesView,
  PeopleView,
  SprintBarsView,
  TableView,
  TeamView,
} from "./widget-views";
import { ChecklistView } from "./checklist";
import { Conditions, describeConditions } from "./conditions";
import { KindParts } from "./parts";
import { GoalProgressView } from "./goal-progress";
import { WorkItemsBehind } from "./work-items-behind";
import type { TElement, TOpenItems } from "./work-items-behind";
import { SprintsView } from "./sprints";

/** A widget's width, in twelfths of the dashboard, and its height, in rows, in words. */
export const WIDTH_WORDS: Record<number, string> = {
  3: "A quarter",
  4: "A third",
  6: "A half",
  8: "Two thirds",
  12: "The full width",
};
export const heightWords = (rows: number) => plural(rows, "row");

export const SHARING_NOTE: Record<TTeamosSharing, string> = {
  private: "Only you see it.",
  workspace:
    "The members of its project see it (with no project, everyone in the workspace), each with their own figures.",
};

const BLANK_FILTERS: TTeamosWidgetFilters = {
  state_groups: [],
  priorities: [],
  period: "all",
  assignee: "anyone",
  overdue: false,
  where: [],
  match: "all",
};

/** What the period counts, by the widget's measure (widgets.MEASURES) or its table's columns. */
function periodNote(kind: TTeamosWidgetKind | undefined, config: TTeamosWidgetConfig): string {
  if (kind?.kind === "line")
    return String(config.series).endsWith("_time")
      ? "The chart runs over this period: the time in progress in each day, week or month."
      : "The chart runs over this period.";
  if (kind?.kind === "table" && config.columns === "measures")
    return "Work items completed in it, and time in progress during it.";
  const measure = config.measure as TTeamosMeasure | undefined;
  if (measure === "completed" || measure === "average_time") return "Work items completed in it.";
  if (measure === "total_time") return "Time in progress during it.";
  return "Work items created in it.";
}

/** The filters every counting kind takes, out of a widget's settings: what a new kind keeps. */
const filtersOf = (config: TTeamosWidgetConfig): TTeamosWidgetFilters => {
  const keys = Object.keys(BLANK_FILTERS) as (keyof TTeamosWidgetFilters)[];
  return Object.fromEntries(keys.map((key) => [key, config[key] ?? BLANK_FILTERS[key]])) as TTeamosWidgetFilters;
};

/** A kind's options at their defaults. */
const defaultsOf = (kind: TTeamosWidgetKind | undefined): Record<string, unknown> =>
  Object.fromEntries((kind?.options ?? []).map((option) => [option.key, option.default]));

const toggled = (list: string[], item: string, on: boolean) =>
  on ? [...list.filter((x) => x !== item), item] : list.filter((x) => x !== item);

/** A widget's filters in words: "Todo, In progress · High · Last 30 days". Empty when it has none set, and for a
 * kind without the filters (Me and the team). Its project is the dashboard's. */
export function describeFilters(config: TTeamosWidgetFilters, choices: TTeamosDashboardChoices): string {
  if (!config.state_groups) return "";
  const parts: string[] = [];
  const measure = (config as TTeamosWidgetConfig).measure as TTeamosMeasure | undefined;
  if (measure && measure !== "items") parts.push(MEASURE_WORDS[measure] ?? measure);
  if (config.state_groups.length) parts.push(groupsInWords(config.state_groups));
  if (config.priorities.length) parts.push(config.priorities.map((p) => PRIORITY_LABELS[p] ?? p).join(", "));
  if (config.period !== "all") parts.push(choices.periods.find((p) => p.id === config.period)?.label ?? config.period);
  if (config.assignee === "me") parts.push("Assigned to you");
  if (config.assignee === "nobody") parts.push("Assigned to nobody");
  if (config.overdue) parts.push("Overdue");
  const conditions = describeConditions(config.where ?? [], choices);
  if (config.match === "any" && conditions.length) parts.push(conditions.join(" or "));
  else parts.push(...conditions);
  return parts.join(" · ");
}

/** State groups in words: the open ones and all but the cancelled each have a word of their own. */
function groupsInWords(groups: string[]): string {
  const open = ["backlog", "unstarted", "started"].every((g) => groups.includes(g));
  if (open && groups.length === 3) return "Open";
  if (open && groups.length === 4 && groups.includes("completed")) return "Not cancelled";
  return groups.map((g) => GROUP_LABELS[g] ?? g).join(", ");
}

/** The kinds whose period is switched while looking, and the periods offered. */
const PERIOD_SWITCH = new Set(["line", "leaderboard", "sprints", "sprint_flow", "sprint_bars", "sprint_carry"]);
const SPRINT_KINDS = new Set(["sprints", "sprint_flow", "sprint_bars", "sprint_carry"]);
const SPLITS = [
  { id: "assignee", label: "By assignee" },
  { id: "none", label: "Combined" },
];
const SWITCH_PERIODS = [
  { id: "7d", label: "7 days" },
  { id: "30d", label: "30 days" },
  { id: "90d", label: "90 days" },
];

/** A widget's body: what it counts for the person looking, read when it is shown. */
export function WidgetBody({
  workspaceSlug,
  dashboardId,
  widget,
  choices,
  project,
}: {
  workspaceSlug: string;
  dashboardId: string;
  widget: TTeamosWidget;
  choices: TTeamosDashboardChoices;
  /** The dashboard's project, which every widget counts: a new one is counted again, though no widget changed. */
  project: TTeamosDashboardProject | null;
}) {
  // A look at another stretch of time than the widget's own (a chart over time, a ranking, sprints): nothing is
  // saved.
  const [look, setLook] = useState<Record<string, string>>({});
  // The figure whose work items are open in a dialog: a number, a bar, or a point of a line.
  const [behind, setBehind] = useState<{ element: TElement; title: string } | null>(null);
  const onOpen: TOpenItems = (element, title) => setBehind({ element, title });
  const own = widget.config as Record<string, string | undefined>;
  const period = look.period ?? own.period;
  const sprints = SPRINT_KINDS.has(widget.kind);
  const quartersOf = (key: string) =>
    choices.kinds.find((k) => k.kind === widget.kind)?.options.find((o) => o.key === key)?.choices ?? [];
  const { data, error } = useSWR(
    `TEAMOS_WIDGET_${widget.id}_${widget.updated_at}_${projectValue(project)}_${JSON.stringify(look)}`,
    () => dashboardsService.widgetData(workspaceSlug, dashboardId, widget.id, look),
    { revalidateOnFocus: true }
  );
  // The filters it has set, in words. A widget of scores, goals or sprints takes none: the filters do not apply to it.
  const counted =
    widget.kind.startsWith("kpi_") || sprints || widget.kind === "goal_progress" || widget.kind === "goals"
      ? ""
      : describeFilters({ ...widget.config, period } as TTeamosWidgetFilters, choices);
  return (
    <div className="flex min-h-0 flex-1 flex-col justify-between gap-2">
      {PERIOD_SWITCH.has(widget.kind) && (
        <div role="group" aria-label="Period" className="flex flex-wrap items-center gap-1">
          {[...SWITCH_PERIODS, ...(sprints ? [{ id: "quarters", label: "Quarters" }] : [])].map((p) => (
            <button
              key={p.id}
              type="button"
              aria-pressed={period === p.id}
              className={`rounded-md border px-2 py-0.5 text-body-xs-medium ${
                period === p.id
                  ? "border-accent-strong text-accent-primary"
                  : "border-subtle text-secondary hover:bg-layer-1"
              }`}
              onClick={() => setLook({ ...look, period: p.id })}
            >
              {p.label}
            </button>
          ))}
          {sprints &&
            period === "quarters" &&
            (["quarter_a", "quarter_b"] as const).map((key, k) => (
              <span key={key} className="flex items-center gap-1">
                {k === 1 && <span className="text-body-xs-regular text-tertiary">vs</span>}
                <select
                  aria-label={k === 0 ? "First quarter" : "Second quarter"}
                  className="rounded-md border border-subtle bg-surface-1 px-1 py-0.5 text-body-xs-medium text-primary"
                  value={look[key] ?? own[key] ?? (k === 0 ? "last" : "this")}
                  onChange={(event) => setLook({ ...look, [key]: event.target.value })}
                >
                  {quartersOf(key).map((q) => (
                    <option key={String(q.id)} value={String(q.id)}>
                      {q.label}
                    </option>
                  ))}
                </select>
              </span>
            ))}
        </div>
      )}
      {widget.kind === "sprint_carry" && (
        <div role="group" aria-label="Each bar" className="flex flex-wrap items-center gap-1">
          {SPLITS.map((split) => {
            const pressed = (look.split ?? own.split ?? "assignee") === split.id;
            return (
              <button
                key={split.id}
                type="button"
                aria-pressed={pressed}
                className={`rounded-md border px-2 py-0.5 text-body-xs-medium ${
                  pressed ? "border-accent-strong text-accent-primary" : "border-subtle text-secondary hover:bg-layer-1"
                }`}
                onClick={() => setLook({ ...look, split: split.id })}
              >
                {split.label}
              </button>
            );
          })}
        </div>
      )}
      {error ? (
        <p role="alert" className="text-body-sm-regular text-danger-primary">
          This widget could not be counted: {(error as Error).message}
        </p>
      ) : !data ? (
        <p className="text-body-sm-regular text-tertiary">Counting…</p>
      ) : (
        <div className="flex min-h-0 flex-1 flex-col gap-1">
          {data.kind === "count" && <CountView title={widget.title} data={data} onOpen={onOpen} />}
          {(data.kind === "bar" || data.kind === "sprint_carry") && (
            <BarView title={widget.title} data={data} workspaceSlug={workspaceSlug} onOpen={onOpen} />
          )}
          {data.kind === "bar_rows" && <BarRowsView title={widget.title} data={data} onOpen={onOpen} />}
          {(data.kind === "line" || data.kind === "sprint_flow") && (
            <LineView title={widget.title} data={data} onOpen={onOpen} />
          )}
          {data.kind === "sprint_bars" && <SprintBarsView title={widget.title} data={data} onOpen={onOpen} />}
          {behind && (
            <WorkItemsBehind
              workspaceSlug={workspaceSlug}
              dashboardId={dashboardId}
              widgetId={widget.id}
              look={look}
              element={behind.element}
              title={behind.title}
              onClose={() => setBehind(null)}
            />
          )}
          {data.kind === "sprints" && <SprintsView title={widget.title} data={data} />}
          {data.kind === "table" && <TableView title={widget.title} data={data} workspaceSlug={workspaceSlug} />}
          {data.kind === "list" && <ListView title={widget.title} data={data} workspaceSlug={workspaceSlug} />}
          {data.kind === "checklist" && <ChecklistView title={widget.title} data={data} onOpen={onOpen} />}
          {data.kind === "leaderboard" && <LeaderboardView title={widget.title} data={data} />}
          {data.kind === "team" && <TeamView title={widget.title} data={data} />}
          {data.kind === "people" && <PeopleView title={widget.title} data={data} />}
          {data.kind === "modules" && <ModulesView title={widget.title} data={data} />}
          {data.kind === "kpi_score" && <KpiScoreView title={widget.title} data={data} />}
          {data.kind === "kpi_scorecard" && <KpiScorecardView title={widget.title} data={data} />}
          {data.kind === "kpi_people" && <KpiPeopleView title={widget.title} data={data} />}
          {data.kind === "goal_progress" && <GoalProgressView data={data} workspaceSlug={workspaceSlug} />}
          {data.kind === "goals" && <GoalsView title={widget.title} data={data} workspaceSlug={workspaceSlug} />}
          {data.note && <p className="text-body-xs-regular text-secondary">{data.note}</p>}
        </div>
      )}
      {counted && (
        <p className="truncate text-body-xs-regular text-tertiary" title={counted}>
          {counted}
        </p>
      )}
    </div>
  );
}

/** Where a new dashboard may start: empty ("empty"), a template ("template:<id>") or a copy ("copy:<id>"), with
 * the name it suggests. */
export type TDashboardStart = { id: string; label: string; description?: string; name?: string; project?: string };

/** The choice that means a dashboard's times are those its work items spent in progress. */
const IN_PROGRESS = "in_progress";

/** The Project choice that means every project of whoever is looking. */
const ALL_PROJECTS = "all";
/** The choice that keeps a dashboard's project the person is not in, and so is not told (ADR 0010). */
const HIDDEN_PROJECT = "hidden";

/** A dashboard's project in words: its name, "A project you are not in", or what counting all of them is called. */
export function projectLabel(project: TTeamosDashboardProject | null, all: string): string {
  if (!project) return all;
  if (project.hidden) return "A project you are not in";
  return `${project.name} (${project.identifier})`;
}

/** The value of the dashboard's project in the project choice. */
const projectValue = (project: TTeamosDashboardProject | null) =>
  !project ? ALL_PROJECTS : project.hidden ? HIDDEN_PROJECT : project.id;

/** The start's part of a new dashboard's POST. */
const startInput = (start: string): TTeamosDashboardInput =>
  start.startsWith("template:")
    ? { template: start.slice("template:".length) }
    : start.startsWith("copy:")
      ? { copy_of: start.slice("copy:".length) }
      : {};

/** "New dashboard", "Make a copy" and "Edit the dashboard": its project first, where a new one starts, its name,
 * what it is for, and who sees it. */
export function DashboardDialog({
  open,
  dashboard,
  choices,
  starts = [],
  start: firstStart = "empty",
  onClose,
  save,
}: {
  open: boolean;
  dashboard: TTeamosDashboard | null;
  choices: TTeamosDashboardChoices;
  starts?: TDashboardStart[];
  start?: string;
  onClose: () => void;
  save: (input: TTeamosDashboardInput) => Promise<void>;
}) {
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [sharing, setSharing] = useState<TTeamosSharing>("private");
  const [project, setProject] = useState(ALL_PROJECTS);
  const [start, setStart] = useState("empty");
  const [timeStart, setTimeStart] = useState(IN_PROGRESS);
  const [timeEnd, setTimeEnd] = useState("");
  const [everyone, setEveryone] = useState(false);
  useEffect(() => {
    if (!open) return;
    setTimeStart(dashboard?.time?.start ?? IN_PROGRESS);
    setTimeEnd(dashboard?.time?.end ?? "");
    setEveryone(dashboard?.counts_everyone ?? false);
    setName(dashboard?.name ?? starts.find((s) => s.id === firstStart)?.name ?? "");
    setDescription(dashboard?.description ?? "");
    setSharing(dashboard?.sharing ?? "private");
    setProject(dashboard ? projectValue(dashboard.project) : projectOf(starts.find((s) => s.id === firstStart)));
    setStart(firstStart);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- the starts are read when the dialog opens
  }, [open, dashboard, firstStart]);
  const owns = !dashboard || dashboard.mine;
  const projectOptions = [
    { value: ALL_PROJECTS, label: "All your projects" },
    ...choices.projects.map((p) => ({ value: p.id, label: `${p.name} (${p.identifier})` })),
    // A dashboard's project the person is not in (an admin keeping a shared one) stays a choice, unnamed.
    ...(dashboard?.project?.hidden ? [{ value: HIDDEN_PROJECT, label: projectLabel(dashboard.project, "") }] : []),
  ];
  const projectOf = (s: TDashboardStart | undefined) =>
    s?.project && choices.projects.some((p) => p.id === s.project) ? s.project : ALL_PROJECTS;
  const picked = starts.find((s) => s.id === start);
  // The two fields are the project's: offered once the dashboard is made, while its project stays.
  const timeFields = dashboard?.time_fields ?? [];
  const timed = Boolean(dashboard) && timeFields.length >= 2 && project === projectValue(dashboard?.project ?? null);
  // An admin turns it on, for a dashboard of one project; whoever changes the dashboard may turn it off.
  const everyones = project !== ALL_PROJECTS && (choices.may_count_everyone || Boolean(dashboard?.counts_everyone));
  const pick = (value: string) => {
    const before = starts.find((s) => s.id === start);
    const next = starts.find((s) => s.id === value);
    // A name the person typed stays; one the last start suggested follows the new one.
    if (!name.trim() || name === before?.name) setName(next?.name ?? "");
    // A copy counts the project of the dashboard it copies, when it is one of the person's.
    if (project === projectOf(before)) setProject(projectOf(next));
    setStart(value);
  };
  return (
    <StructureDialog
      open={open}
      title={dashboard ? `Edit "${dashboard.name}"` : "New dashboard"}
      submitLabel={dashboard ? "Save" : "Make the dashboard"}
      onClose={onClose}
      onSubmit={() =>
        save({
          name,
          description: description.trim() || null,
          ...(owns && (!dashboard || sharing !== dashboard.sharing) ? { sharing } : {}),
          ...(!dashboard || project !== projectValue(dashboard.project)
            ? { project: project === ALL_PROJECTS ? null : project }
            : {}),
          ...(everyones && everyone !== (dashboard?.counts_everyone ?? false) ? { counts_everyone: everyone } : {}),
          ...(dashboard ? {} : startInput(start)),
          ...(timed ? { time: timeStart === IN_PROGRESS ? null : { start: timeStart, end: timeEnd } } : {}),
        })
      }
    >
      <SelectField<string>
        label="Project"
        width="fit"
        size="md"
        value={project}
        description={
          project === ALL_PROJECTS
            ? "Every widget counts the projects of whoever is looking."
            : "Every widget counts this project. Someone who is not in it sees nothing counted."
        }
        onValueChange={(value) => setProject(value ?? ALL_PROJECTS)}
        options={projectOptions}
      />
      {!dashboard && starts.length > 1 && (
        <SelectField<string>
          label="Start from"
          width="fit"
          size="md"
          value={start}
          description={picked?.description}
          onValueChange={(value) => pick(value ?? "empty")}
          options={starts.map((s) => ({ value: s.id, label: s.label }))}
        />
      )}
      {!dashboard && starts.length === 1 && picked?.description && (
        <p className="text-body-sm-regular text-secondary">{picked.description}</p>
      )}
      {timed && (
        <div className="flex flex-wrap items-start gap-3">
          <SelectField<string>
            label="Time runs from"
            width="fit"
            size="md"
            value={timeStart}
            description="What its widgets count as time."
            onValueChange={(value) => setTimeStart(value ?? IN_PROGRESS)}
            options={[
              { value: IN_PROGRESS, label: "Time in progress" },
              ...timeFields.map((f) => ({ value: f.key, label: f.label })),
            ]}
          />
          {timeStart !== IN_PROGRESS && (
            <SelectField<string>
              label="To"
              width="fit"
              size="md"
              value={timeEnd}
              onValueChange={(value) => setTimeEnd(value ?? "")}
              options={timeFields.filter((f) => f.key !== timeStart).map((f) => ({ value: f.key, label: f.label }))}
            />
          )}
        </div>
      )}
      <InputField
        size="lg"
        orientation="vertical"
        name="name"
        label="Name"
        value={name}
        onChange={(event) => setName(event.target.value)}
      />
      <TextAreaField
        size="lg"
        label="What it is for"
        name="description"
        rows={2}
        value={description}
        onChange={(event) => setDescription(event.target.value)}
      />
      <RadioGroupField
        label="Who sees it"
        name="sharing"
        size="md"
        density="compact"
        value={sharing}
        disabled={!owns}
        hint={owns ? SHARING_NOTE[sharing] : "Only its owner shares it or makes it private."}
        onValueChange={(value) => setSharing(value as TTeamosSharing)}
      >
        {choices.sharing.map((s) => (
          <RadioGroupFieldOption key={s.id} value={s.id} label={s.label} />
        ))}
      </RadioGroupField>
      {everyones && (
        <CheckboxField
          size="md"
          label="Count everyone's work items"
          description="Whoever sees it is counted all the work items of its project, not only their own."
          checked={everyone}
          onCheckedChange={(on) => setEveryone(on === true)}
        />
      )}
    </StructureDialog>
  );
}

type TWidgetForm = { kind: string; title: string; width: number; height: number; config: TTeamosWidgetConfig };

/** "Add a widget" and "Edit": its kind (when added), title, filters and size. */
export function WidgetDialog({
  open,
  widget,
  choices,
  onClose,
  save,
}: {
  open: boolean;
  widget: TTeamosWidget | null;
  choices: TTeamosDashboardChoices;
  onClose: () => void;
  save: (input: TTeamosWidgetInput) => Promise<void>;
}) {
  const first = choices.kinds[0];
  const [form, setForm] = useState<TWidgetForm>({
    kind: first?.kind ?? "",
    title: "",
    width: first?.width ?? 3,
    height: first?.height ?? 1,
    config: Object.assign({}, BLANK_FILTERS, defaultsOf(first)),
  });
  useEffect(() => {
    if (!open) return;
    setForm(
      widget
        ? { kind: widget.kind, title: widget.title, width: widget.width, height: widget.height, config: widget.config }
        : {
            kind: first?.kind ?? "",
            title: "",
            width: first?.width ?? 3,
            height: first?.height ?? 1,
            config: Object.assign({}, BLANK_FILTERS, defaultsOf(first)),
          }
    );
  }, [open, widget, first]);
  const config = form.config;
  const setConfig = (change: Partial<TTeamosWidgetConfig>) =>
    setForm((f) => ({ ...f, config: { ...f.config, ...change } }));
  const kind = choices.kinds.find((k) => k.kind === form.kind);
  const labels = (config.labels ?? {}) as Record<string, string>;
  const chosenStates = new Set(config.state_groups);
  const chosenPriorities = new Set(config.priorities);
  // The figures its settings show now: a table's columns by state, or its measures; a chart's lines.
  const shownFigures = (kind?.figures ?? []).filter(
    (f) =>
      !f.when ||
      String(config[f.when.key] ?? kind?.options.find((o) => o.key === f.when?.key)?.default) === String(f.when.value)
  );

  return (
    <StructureDialog
      open={open}
      title={widget ? `Edit "${widget.title}"` : "Add a widget"}
      submitLabel={widget ? "Save" : "Add the widget"}
      onClose={onClose}
      onSubmit={() =>
        save({
          ...(widget ? {} : { kind: form.kind }),
          title: form.title,
          config: form.config,
          width: form.width,
          height: form.height,
        })
      }
    >
      {!widget && (
        <SelectField<string>
          label="Kind"
          width="fit"
          size="md"
          value={form.kind}
          description={kind?.description}
          onValueChange={(value) => {
            const picked = choices.kinds.find((k) => k.kind === value);
            if (picked)
              setForm((f) => ({
                ...f,
                kind: picked.kind,
                width: picked.width,
                height: picked.height,
                // The filters chosen stay; the last kind's own options and its figures' labels go, which the
                // new kind would refuse (a label for a figure it does not have).
                config: Object.assign({}, filtersOf(f.config), defaultsOf(picked)),
              }));
          }}
          options={choices.kinds.map((k) => ({ value: k.kind, label: k.label }))}
        />
      )}
      <InputField
        size="lg"
        orientation="vertical"
        name="title"
        label="Title"
        value={form.title}
        onChange={(event) => setForm((f) => ({ ...f, title: event.target.value }))}
      />
      {(kind?.options ?? []).map((option) =>
        typeof option.default === "boolean" ? (
          <CheckboxField
            key={option.key}
            size="md"
            label={option.label}
            description={option.hint || undefined}
            checked={config[option.key] === true}
            onCheckedChange={(on) => setConfig({ [option.key]: on === true })}
          />
        ) : (
          <SelectField<string>
            key={option.key}
            label={option.label}
            width="fit"
            size="md"
            description={option.hint || undefined}
            value={String(config[option.key] ?? option.default)}
            onValueChange={(value) =>
              setConfig({ [option.key]: option.choices.find((c) => String(c.id) === value)?.id ?? option.default })
            }
            options={option.choices.map((c) => ({ value: String(c.id), label: c.label }))}
          />
        )
      )}
      <KindParts parts={kind?.parts ?? []} config={config} choices={choices} setConfig={setConfig} />
      {shownFigures.length > 0 && (
        <fieldset className="flex flex-col gap-2">
          <legend className="mb-1 text-body-sm-medium text-primary">Labels</legend>
          <p className="text-body-xs-regular text-tertiary">
            What its readers see for each figure, in your own words. Left empty, a figure keeps its usual name.
          </p>
          <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
            {shownFigures.map((f) => (
              <InputField
                key={f.id}
                size="md"
                orientation="vertical"
                name={`label-${f.id}`}
                label={f.label}
                placeholder={f.label}
                maxLength={40}
                value={labels[f.id] ?? ""}
                onChange={(event) => setConfig({ labels: { ...labels, [f.id]: event.target.value } })}
              />
            ))}
          </div>
        </fieldset>
      )}
      {kind?.filters !== false && (
        <>
          <fieldset className="flex flex-col gap-2">
            <legend className="mb-1 text-body-sm-medium text-primary">States</legend>
            <p className="text-body-xs-regular text-tertiary">None chosen: every state.</p>
            <div className="flex flex-wrap gap-x-4 gap-y-2">
              {choices.state_groups.map((g) => (
                <CheckboxField
                  key={g}
                  size="md"
                  label={GROUP_LABELS[g] ?? g}
                  checked={chosenStates.has(g)}
                  onCheckedChange={(on) => setConfig({ state_groups: toggled(config.state_groups, g, on === true) })}
                />
              ))}
            </div>
          </fieldset>
          <fieldset className="flex flex-col gap-2">
            <legend className="mb-1 text-body-sm-medium text-primary">Priorities</legend>
            <p className="text-body-xs-regular text-tertiary">None chosen: every priority.</p>
            <div className="flex flex-wrap gap-x-4 gap-y-2">
              {choices.priorities.map((p) => (
                <CheckboxField
                  key={p}
                  size="md"
                  label={PRIORITY_LABELS[p] ?? p}
                  checked={chosenPriorities.has(p)}
                  onCheckedChange={(on) => setConfig({ priorities: toggled(config.priorities, p, on === true) })}
                />
              ))}
            </div>
          </fieldset>
          <div className="flex flex-wrap gap-4">
            <SelectField<string>
              label="Period"
              width="fit"
              size="md"
              description={periodNote(kind, config)}
              value={config.period}
              onValueChange={(value) => setConfig({ period: value ?? "all" })}
              options={choices.periods.map((p) => ({ value: p.id, label: p.label }))}
            />
            <SelectField<string>
              label="Assignee"
              width="fit"
              size="md"
              value={config.assignee}
              onValueChange={(value) =>
                setConfig({ assignee: (value ?? "anyone") as TTeamosWidgetFilters["assignee"] })
              }
              options={choices.assignees.map((a) => ({ value: a.id, label: a.label }))}
            />
          </div>
          <CheckboxField
            size="md"
            label="Overdue only"
            description="Due before today, and not done or cancelled."
            checked={config.overdue}
            onCheckedChange={(on) => setConfig({ overdue: on === true })}
          />
          <Conditions
            where={config.where ?? []}
            match={config.match ?? "all"}
            choices={choices}
            onMatch={(match) => setConfig({ match })}
            onChange={(where) => setConfig({ where })}
          />
        </>
      )}
      <div className="flex flex-wrap gap-4">
        <SelectField<string>
          label="Width"
          width="fit"
          size="md"
          value={String(form.width)}
          onValueChange={(value) => setForm((f) => ({ ...f, width: Number(value) }))}
          options={choices.widths.map((w) => ({ value: String(w), label: WIDTH_WORDS[w] ?? String(w) }))}
        />
        <SelectField<string>
          label="Height"
          width="fit"
          size="md"
          value={String(form.height)}
          onValueChange={(value) => setForm((f) => ({ ...f, height: Number(value) }))}
          options={choices.heights.map((h) => ({ value: String(h), label: heightWords(h) }))}
        />
      </div>
    </StructureDialog>
  );
}
