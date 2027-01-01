/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { useState } from "react";
import type { MouseEvent } from "react";
import Link from "next/link";
import { BarChart } from "@plane/blocks/charts/bar-chart";
import { LineChart } from "@plane/blocks/charts/line-chart";
import { CHART_COLOR_PALETTES, STATE_GROUPS } from "@plane/constants";
import { renderFormattedDate } from "@plane/utils";
import { PRIORITY_LABELS, plural } from "@/teamos/components/format";
import { GoalProgress, GoalRoles, GoalStatusBadge, MarkBadge, points } from "@/teamos/components/kpis/common";
import { ListTable } from "./checklist";
import { Detail } from "./goal-progress";
import { WorkItemsTable, daySaid } from "./work-items-behind";
import type { TOpenItems } from "./work-items-behind";
import type { TTeamosGroupCounts, TTeamosMeasure, TTeamosModuleShare, TTeamosWidgetData } from "@/teamos/types";

/** How each kind of widget draws its figures (widgets.py computes them, for the person looking). A chart can be
 * turned into the table of its figures, which is also what a screen reader is offered. */

type TData<K extends TTeamosWidgetData["kind"]> = Extract<TTeamosWidgetData, { kind: K }>;

/** A line chart's figures: of the Line chart, and of the sprints' lines. */
type TLine = Extract<TTeamosWidgetData, { unit: string }>;

const numbers = new Intl.NumberFormat();
const fmt = (n: number) => numbers.format(n);
/** Plane's chart palette, in an order where neighbouring series differ most: blue, green, pink, amber, teal, violet. */
const PALETTE = [0, 3, 2, 4, 5, 1, 6, 7, 8, 9].map((k) => CHART_COLOR_PALETTES[0].light[k]);
const PRIORITY_COLORS: Record<string, string> = {
  urgent: "#991b1b",
  high: "#ef4444",
  medium: "#f59e0b",
  low: "#16a34a",
  none: "#a3a3a3",
};
const groupColor = (group: string) => STATE_GROUPS[group as keyof TTeamosGroupCounts]?.color ?? PALETTE[0];
const BY_WORDS: Record<string, string> = {
  state_group: "State",
  priority: "Priority",
  assignee: "Assignee",
  project: "Project",
  label: "Label",
  age: "In progress for",
  sprint: "Sprint",
};
const UNIT_WORDS = { day: "Day", week: "Week", month: "Month", sprint: "Sprint" };
const LEGEND = { align: "center", verticalAlign: "bottom", layout: "horizontal" } as const;
const MARGIN = { top: 8, right: 8, bottom: 4, left: -16 };

/** The value axis from 0 to the largest count (at least 1), in whole numbers: at most 5 ticks. */
function valueAxis(values: number[]) {
  const top = Math.max(1, ...values);
  return { domain: [0, top] as [number, number], ticks: Math.min(top, 4) + 1 };
}

const small = "text-body-xs-regular text-tertiary";

/** "45m", "1h 05m": a time in whole minutes. */
export const duration = (minutes: number) =>
  minutes < 60 ? `${minutes}m` : `${Math.floor(minutes / 60)}h ${String(minutes % 60).padStart(2, "0")}m`;
const TIMES = new Set(["average_time", "total_time"]);
/** A figure in words: a time as a duration, a count as a number, nothing as a dash. */
const figure = (value: number | null | undefined, id: string) =>
  value == null ? "—" : TIMES.has(id) ? duration(value) : fmt(value);
export const MEASURE_WORDS: Record<TTeamosMeasure, string> = {
  items: "Work items",
  completed: "Completed",
  average_time: "Average time in progress",
  total_time: "Total time in progress",
};
const th = "border-b border-subtle px-2 py-1 text-left text-body-xs-medium text-secondary";
const td = "border-b border-subtle px-2 py-1 text-body-xs-regular text-primary";

function Notes({ lines }: { lines: (string | false | null | undefined)[] }) {
  const shown = lines.filter((line): line is string => Boolean(line));
  if (!shown.length) return null;
  return (
    <div className="flex flex-col">
      {shown.map((line) => (
        <p key={line} className={small}>
          {line}
        </p>
      ))}
    </div>
  );
}

/** "Show the figures" / "Show the chart". */
function Toggle({ table, onToggle }: { table: boolean; onToggle: () => void }) {
  return (
    <button
      type="button"
      aria-pressed={table}
      onClick={onToggle}
      className="self-start text-body-xs-medium text-accent-primary hover:underline"
    >
      {table ? "Show the chart" : "Show the figures"}
    </button>
  );
}

function FiguresTable({
  label,
  head,
  rows,
  onRow,
}: {
  label: string;
  head: string[];
  rows: (string | number)[][];
  /** With it, a row's name is a button that opens the work items of that row. */
  onRow?: (row: number) => void;
}) {
  return (
    <div className="min-h-0 flex-1 overflow-auto">
      <table aria-label={label} className="w-full border-collapse">
        <thead>
          <tr>
            {head.map((h, k) => (
              <th key={h} scope="col" className={`${th} ${k ? "text-right" : ""}`}>
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, at) => (
            <tr key={String(row[0])}>
              {head.map((column, k) => (
                <td key={column} className={`${td} ${k ? "text-right tabular-nums" : ""}`}>
                  {k === 0 && onRow ? (
                    <button
                      type="button"
                      className="text-left hover:underline"
                      aria-label={`${row[0]}: open its work items`}
                      onClick={() => onRow(at)}
                    >
                      {row[0]}
                    </button>
                  ) : typeof row[k] === "number" ? (
                    fmt(row[k] as number)
                  ) : (
                    row[k]
                  )}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** How a change reads in words, and whether going up is good (null: neither). */
function describeChange(measure: TData<"count">["measure"], change: number): { words: string; good: boolean | null } {
  const up = change > 0;
  const size = Math.abs(change);
  if (measure === "average_time") return { words: `${duration(size)} ${up ? "slower" : "faster"}`, good: !up };
  if (measure === "total_time") return { words: `${duration(size)} ${up ? "more" : "less"}`, good: null };
  return { words: `${fmt(size)} ${up ? "more" : "fewer"}`, good: up };
}

function toneFor(good: boolean | null): string {
  if (good == null) return "text-tertiary";
  return good ? "text-success-primary" : "text-danger-primary";
}

/** The change from the period before: a shorter average time is better, more completed is better. */
function Change({ data }: { data: TData<"count"> }) {
  const { value, before, measure } = data;
  if (value == null || before == null)
    return (
      <p className={small}>{value == null ? "Nothing to average in this period." : "None in the period before."}</p>
    );
  const change = value - before;
  if (change === 0) return <p className={small}>Same as the period before.</p>;
  const { words, good } = describeChange(measure, change);
  return (
    <p
      className={`text-body-xs-regular ${toneFor(good)}`}
    >{`${change > 0 ? "▲" : "▼"} ${words} than the period before`}</p>
  );
}

/** How far a number is towards its target. The figures are beside it, so it says nothing by itself. */
function Meter({ value, target }: { value: number; target: number }) {
  return (
    <span aria-hidden="true" className="my-1 block h-1.5 overflow-hidden rounded-sm bg-layer-3">
      <span
        className="block h-full rounded-sm"
        style={{ width: `${Math.min(100, (value / target) * 100)}%`, backgroundColor: PALETTE[0] }}
      />
    </span>
  );
}

export function CountView({ title, data, onOpen }: { title: string; data: TData<"count">; onOpen: TOpenItems }) {
  const shown = figure(data.value, data.measure);
  const color = data.alert && data.value ? "text-danger-primary" : "text-primary";
  return (
    <div className="flex flex-col gap-0.5">
      <p
        className={`text-h3-semibold tabular-nums ${color}`}
        aria-label={`${title}: ${shown}${data.target ? ` of ${fmt(data.target)}` : ""}`}
      >
        {data.value ? (
          <button
            type="button"
            className="hover:underline"
            title="Open its work items"
            onClick={() => onOpen({}, title)}
          >
            {shown}
          </button>
        ) : (
          shown
        )}
        {data.target && <span className="text-body-sm-regular text-tertiary">{` of ${fmt(data.target)}`}</span>}
      </p>
      {data.target && <Meter value={data.value ?? 0} target={data.target} />}
      {data.compared && <Change data={data} />}
    </div>
  );
}

type TBarRows = Extract<TTeamosWidgetData, { kind: "bar_rows" }>;

/** Bars drawn sideways, a row each with its name and its number: by state, in the colour of the state's group, or
 * the open work items by assignee. A row opens its work items. */
export function BarRowsView({ title, data, onOpen }: { title: string; data: TBarRows; onOpen: TOpenItems }) {
  const most = Math.max(1, ...data.bars.map((bar) => bar.total));
  // A field that has gone leaves no bars: the server's note says so.
  const gone = data.show.startsWith("field:") && !data.by_label;
  if (!data.bars.length) return <p className={small}>{gone ? data.notes[0] : "No work item matches its filters."}</p>;
  return (
    <div className="flex min-h-0 flex-1 flex-col gap-1">
      <ul aria-label={title} className="flex min-h-0 flex-1 flex-col gap-1 overflow-y-auto">
        {data.bars.map((bar) => (
          <li key={bar.id ?? "none"}>
            <button
              type="button"
              disabled={bar.total <= 0}
              onClick={() => onOpen({ bar: bar.id ?? "none" }, `${title}: ${bar.label}`)}
              className="grid w-full grid-cols-[minmax(0,9rem)_minmax(0,1fr)_2.5rem] items-center gap-2 rounded-sm px-1 py-1 text-left hover:bg-layer-1"
            >
              <span className="truncate text-body-xs-regular text-secondary" title={bar.label}>
                {bar.label}
              </span>
              <span className="h-3 rounded-sm bg-layer-1">
                <span
                  className="block h-full rounded-sm"
                  style={{
                    width: `${(bar.total / most) * 100}%`,
                    backgroundColor: bar.group ? groupColor(bar.group) : PALETTE[0],
                  }}
                />
              </span>
              <span className="text-right text-body-xs-medium text-primary tabular-nums">{bar.total}</span>
            </button>
          </li>
        ))}
      </ul>
      <Notes
        lines={[
          data.more > 0 && `${plural(data.more, data.by_label ? "more value" : "more assignee")} not shown.`,
          ...data.notes,
        ]}
      />
    </div>
  );
}

type TBar = Extract<TTeamosWidgetData, { bars: unknown[]; stack: boolean }>;

export function BarView({
  title,
  data,
  workspaceSlug,
  onOpen,
}: {
  title: string;
  data: TBar;
  workspaceSlug: string;
  onOpen: TOpenItems;
}) {
  const [table, setTable] = useState(false);
  const sprints = data.by === "sprint";
  // A bar that came with its work items (by age, or carried over from a sprint) opens them: by a click on the bar, or its button under the chart.
  const [opened, setOpened] = useState<string | null>(null);
  // Any other bar's work items are fetched when it is opened (widget_items.py).
  const fetched = data.kind === "bar" && data.by !== "age";
  const listed = data.bars.filter((b) => b.items && b.total > 0);
  const opens = fetched ? data.bars.some((b) => b.total > 0) : listed.length > 0;
  const open = data.bars.find((b) => b.items && b.id === opened);
  const openBar = (bar: TBar["bars"][number]) => {
    if (bar.total <= 0) return;
    if (bar.items) setOpened(bar.id);
    else if (fetched) onOpen({ bar: bar.id ?? "none" }, `${title}: ${bar.label}`);
  };
  const onChart = (event: MouseEvent<HTMLDivElement>) => {
    const bar = (event.target as Element).closest(".recharts-bar-rectangle");
    if (!bar?.parentElement || !opens) return;
    const hit = data.bars[[...bar.parentElement.children].indexOf(bar)];
    if (hit) openBar(hit);
  };
  const fill =
    data.by === "state_group"
      ? (payload: { key: string }) => groupColor(payload.key)
      : data.by === "priority"
        ? (payload: { key: string }) => PRIORITY_COLORS[payload.key] ?? PALETTE[0]
        : PALETTE[0];
  const rows = data.bars.map((b) =>
    Object.assign({ key: b.id ?? "unassigned", name: b.label, total: b.total }, b.counts ?? {})
  );
  const bars = data.stack
    ? data.groups.map((g, k) => ({
        key: g.id,
        label: g.label,
        stackId: "groups",
        // A sprint's parts are people: a colour each, and grey for the rest and for nobody.
        fill: !sprints
          ? groupColor(g.id)
          : g.id === "none" || g.id === "others"
            ? "rgba(128,128,128,0.45)"
            : PALETTE[k % PALETTE.length],
        textClassName: "",
        showPercentage: false,
        showTopBorderRadius: () => false,
        showBottomBorderRadius: () => false,
      }))
    : [
        {
          key: "total",
          label: "Work items",
          stackId: "total",
          fill,
          textClassName: "",
          showPercentage: false,
          showTopBorderRadius: () => true,
          showBottomBorderRadius: () => true,
        },
      ];
  // A work item with two assignees is in two parts of a split bar, so a bar can be taller than its total.
  const axis = valueAxis(
    data.bars.map((b) =>
      data.stack && b.counts
        ? Math.max(
            b.total,
            Object.values(b.counts).reduce((sum, n) => sum + n, 0)
          )
        : b.total
    )
  );
  // A field that has gone leaves no bars: the server's note says so.
  if (data.kind === "bar" && data.by.startsWith("field:") && !data.by_label)
    return <p className={small}>{data.notes[0]}</p>;
  return (
    <div className="flex min-h-0 flex-1 flex-col gap-1">
      <Toggle table={table} onToggle={() => setTable(!table)} />
      {table ? (
        <FiguresTable
          label={`${title}: the figures`}
          head={[data.by_label ?? BY_WORDS[data.by] ?? "", ...data.groups.map((g) => g.label), "Work items"]}
          rows={data.bars.map((b) => [b.label, ...data.groups.map((g) => b.counts?.[g.id] ?? 0), b.total])}
          onRow={opens ? (row) => openBar(data.bars[row]) : undefined}
        />
      ) : (
        // eslint-disable-next-line jsx-a11y/click-events-have-key-events, jsx-a11y/no-static-element-interactions -- the buttons under the chart open the same lists
        <div
          className={`min-h-40 flex-1 ${opens ? "[&_.recharts-bar-rectangle]:cursor-pointer" : ""}`}
          role="img"
          aria-label={`${title}, a bar chart: show the figures to read it.`}
          onClick={onChart}
        >
          {data.bars.length ? (
            <BarChart
              className="size-full"
              data={rows}
              bars={bars}
              barSize={24}
              margin={MARGIN}
              xAxis={{ key: "name" }}
              yAxis={{ key: "total", allowDecimals: false, domain: axis.domain }}
              tickCount={{ y: axis.ticks }}
              legend={data.stack ? LEGEND : undefined}
            />
          ) : (
            <p className={small}>
              {sprints ? "No sprint in this stretch of time." : "No work item matches its filters."}
            </p>
          )}
        </div>
      )}
      {listed.length > 0 && (
        <div role="group" aria-label="Open a bar's work items" className="flex flex-wrap gap-1">
          {listed.map((b) => (
            <button
              key={b.id}
              type="button"
              className="rounded-md border border-subtle px-2 py-0.5 text-body-xs-medium text-secondary hover:bg-layer-1"
              onClick={() => openBar(b)}
            >
              {b.label} · {b.total}
            </button>
          ))}
        </div>
      )}
      {open && (
        <Detail
          title={
            sprints
              ? `Carried over from ${open.label} · ${open.total}`
              : `In progress ${open.label.toLowerCase()} · ${open.total}`
          }
          onClose={() => setOpened(null)}
        >
          <WorkItemsTable
            workspaceSlug={workspaceSlug}
            items={open.items ?? []}
            when={
              sprints
                ? { head: "Moved", of: (item) => `${daySaid(item.since)}${item.to ? ` to ${item.to}` : ""}` }
                : { head: "In progress since", of: (item) => daySaid(item.since) }
            }
          />
          {open.total > (open.items?.length ?? 0) && (
            <p className={small}>{`The ${open.items?.length} longest in progress of ${open.total} are shown.`}</p>
          )}
        </Detail>
      )}
      <Notes
        lines={[
          data.more > 0 &&
            `${data.by_label ? plural(data.more, "value") : data.by === "project" ? plural(data.more, "project") : plural(data.more, "person", "people")} more, with fewer work items, not shown.`,
        ]}
      />
    </div>
  );
}

const day = (iso: string) => new Date(`${iso}T00:00:00`);
function pointLabel(iso: string, unit: TLine["unit"]) {
  if (unit === "sprint") return iso;
  return unit === "month"
    ? day(iso).toLocaleDateString(undefined, { month: "short", year: "numeric" })
    : day(iso).toLocaleDateString(undefined, { day: "numeric", month: "short" });
}
function pointWords(iso: string, unit: TLine["unit"], last: boolean) {
  if (unit === "sprint") return iso;
  const words =
    unit === "month"
      ? day(iso).toLocaleDateString(undefined, { month: "long", year: "numeric" })
      : unit === "week"
        ? `Week of ${day(iso).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" })}`
        : day(iso).toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short", year: "numeric" });
  return last ? `${words} (so far)` : words;
}

export function LineView({ title, data, onOpen }: { title: string; data: TLine; onOpen: TOpenItems }) {
  const [table, setTable] = useState(false);
  const openPoint = (k: number) =>
    onOpen(
      { point: String(k) },
      `${title}: ${pointWords(data.points[k], data.unit, data.unit !== "sprint" && k === data.points.length - 1)}`
    );
  // A click on the chart opens the point nearest to it: the points are spread evenly over the plot's width.
  const onChart = (event: MouseEvent<HTMLDivElement>) => {
    const plot = event.currentTarget.querySelector(".recharts-cartesian-grid")?.getBoundingClientRect();
    const last = data.points.length - 1;
    if (!plot || last < 0 || event.clientY > plot.bottom) return;
    const along = plot.width > 0 ? (event.clientX - plot.left) / plot.width : 0;
    openPoint(Math.min(last, Math.max(0, Math.round(along * last))));
  };
  // A time is drawn in hours (to a tenth), and read in the figures as a duration.
  const drawn = (v: number) => (data.minutes ? Math.round(v / 6) / 10 : v);
  const rows = data.points.map((point, k) =>
    Object.assign(
      { key: point, name: pointLabel(point, data.unit) },
      Object.fromEntries(data.series.map((s) => [s.id, drawn(s.values[k])]))
    )
  );
  const axis = valueAxis(data.series.flatMap((s) => s.values.map(drawn)));
  const lines = data.series.map((s, k) => ({
    key: s.id,
    label: data.minutes ? `${s.label} (hours)` : s.label,
    stroke: PALETTE[k % PALETTE.length],
    fill: PALETTE[k % PALETTE.length],
    dashedLine: false,
    showDot: data.points.length <= 31,
    smoothCurves: false,
  }));
  return (
    <div className="flex min-h-0 flex-1 flex-col gap-1">
      <Toggle table={table} onToggle={() => setTable(!table)} />
      {table ? (
        <FiguresTable
          label={`${title}: the figures`}
          head={[UNIT_WORDS[data.unit], ...data.series.map((s) => s.label)]}
          rows={data.points.map((point, k) => [
            pointWords(point, data.unit, k === data.points.length - 1),
            ...data.series.map((s) => (data.minutes ? duration(s.values[k]) : s.values[k])),
          ])}
          onRow={openPoint}
        />
      ) : (
        // eslint-disable-next-line jsx-a11y/click-events-have-key-events, jsx-a11y/no-static-element-interactions -- each row of the figures opens the same list
        <div
          className="min-h-40 flex-1 cursor-pointer"
          role="img"
          aria-label={`${title}, a line chart: show the figures to read it.`}
          title="Click a point to open its work items"
          onClick={onChart}
        >
          {data.series.length ? (
            <LineChart
              className="size-full"
              data={rows}
              lines={lines}
              margin={MARGIN}
              xAxis={{ key: "name" }}
              yAxis={{ key: data.series[0].id, allowDecimals: data.minutes, domain: axis.domain }}
              tickCount={{ y: axis.ticks }}
              legend={LEGEND}
            />
          ) : (
            <p className={small}>
              {data.unit === "sprint"
                ? "No sprint ended in this time."
                : "None of its projects has a work item to count."}
            </p>
          )}
        </div>
      )}
      <Notes
        lines={[
          data.more > 0 &&
            `${plural(data.more, "project")} with the fewest completed ${data.more === 1 ? "is" : "are"} one line, "Other projects".`,
        ]}
      />
    </div>
  );
}

/** What a sprint's bar shows has one colour, whichever of the two bars shows it: closed is Done's green. */
const SPRINT_BAR_COLORS: Record<string, string> = { closed: groupColor("completed"), added: PALETTE[0] };

/** Two bars a sprint, side by side: what each is set to show (the work items closed in the sprint, those added
 * to it). A click on a sprint, or on its row of the figures, opens the work items behind its two bars. */
export function SprintBarsView({ title, data, onOpen }: { title: string; data: TLine; onOpen: TOpenItems }) {
  const [table, setTable] = useState(false);
  const openSprint = (k: number) => onOpen({ point: String(k) }, `${title}: ${data.points[k]}`);
  // The sprints share the plot's width evenly: a click opens the sprint whose column it falls in.
  const onChart = (event: MouseEvent<HTMLDivElement>) => {
    const plot = event.currentTarget.querySelector(".recharts-cartesian-grid")?.getBoundingClientRect();
    const count = data.points.length;
    if (!plot || !count || plot.width <= 0 || event.clientY > plot.bottom) return;
    const along = (event.clientX - plot.left) / plot.width;
    if (along >= 0 && along <= 1) openSprint(Math.min(count - 1, Math.floor(along * count)));
  };
  const rows = data.points.map((point, k) =>
    Object.assign({ key: String(k), name: point }, Object.fromEntries(data.series.map((s) => [s.id, s.values[k]])))
  );
  const bars = data.series.map((s, k) => ({
    key: s.id,
    label: s.label,
    stackId: s.id, // a stack each, so the two stand side by side
    fill: SPRINT_BAR_COLORS[s.id] ?? PALETTE[k % PALETTE.length],
    textClassName: "",
    showPercentage: false,
    showTopBorderRadius: () => true,
    showBottomBorderRadius: () => true,
  }));
  const axis = valueAxis(data.series.flatMap((s) => s.values));
  // Thinner bars as the sprints get many, so two a sprint still fit.
  const barSize = data.points.length <= 8 ? 20 : data.points.length <= 16 ? 12 : 6;
  return (
    <div className="flex min-h-0 flex-1 flex-col gap-1">
      <Toggle table={table} onToggle={() => setTable(!table)} />
      {table ? (
        <FiguresTable
          label={`${title}: the figures`}
          head={["Sprint", ...data.series.map((s) => s.label)]}
          rows={data.points.map((point, k) => [point, ...data.series.map((s) => s.values[k])])}
          onRow={openSprint}
        />
      ) : (
        // eslint-disable-next-line jsx-a11y/click-events-have-key-events, jsx-a11y/no-static-element-interactions -- each row of the figures opens the same lists
        <div
          className={`min-h-40 flex-1 ${data.series.length ? "cursor-pointer" : ""}`}
          role="img"
          aria-label={`${title}, a bar chart: show the figures to read it.`}
          title={data.series.length ? "Click a sprint to open its work items" : undefined}
          onClick={onChart}
        >
          {data.series.length ? (
            <BarChart
              className="size-full"
              data={rows}
              bars={bars}
              barSize={barSize}
              margin={MARGIN}
              xAxis={{ key: "name" }}
              yAxis={{ key: data.series[0].id, allowDecimals: false, domain: axis.domain }}
              tickCount={{ y: axis.ticks }}
              legend={LEGEND}
            />
          ) : (
            <p className={small}>No sprint in this stretch of time.</p>
          )}
        </div>
      )}
      <Notes lines={[data.more > 0 && `${plural(data.more, "older sprint")} not shown.`]} />
    </div>
  );
}

export function TableView({
  title,
  data,
  workspaceSlug,
}: {
  title: string;
  data: TData<"table">;
  workspaceSlug: string;
}) {
  const rowWord = data.rows_label ?? (data.rows_by === "project" ? "Project" : "Assignee");
  return (
    <div className="flex min-h-0 flex-1 flex-col gap-1">
      <div className="min-h-0 flex-1 overflow-auto">
        <table aria-label={title} className="w-full border-collapse">
          <thead>
            <tr>
              <th scope="col" className={th}>
                {rowWord}
              </th>
              {data.columns.map((c) => (
                <th key={c.id} scope="col" className={`${th} text-right`}>
                  {c.label}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {data.rows.map((row) => (
              <tr key={row.id ?? "unassigned"} aria-label={row.label}>
                <th scope="row" className={`${td} font-normal text-left`}>
                  {data.rows_by === "project" && row.id ? (
                    <Link href={`/${workspaceSlug}/projects/${row.id}/issues/`} className="hover:underline">
                      {row.label}
                    </Link>
                  ) : (
                    row.label
                  )}
                  {row.identifier && <span className={`${small} ml-1`}>{row.identifier}</span>}
                </th>
                {data.columns.map((c) => (
                  <td
                    key={c.id}
                    className={`${td} text-right tabular-nums ${c.id === "overdue" && row.overdue ? "text-danger-primary" : ""}`}
                  >
                    {figure(row[c.id] ?? (TIMES.has(c.id) ? null : 0), c.id)}
                  </td>
                ))}
              </tr>
            ))}
            {!data.rows.length && (
              <tr>
                <td colSpan={data.columns.length + 1} className={td}>
                  {data.rows_by === "project"
                    ? "None of your projects is counted here."
                    : data.rows_by.startsWith("field:") && !data.rows_label
                      ? data.notes[0]
                      : "No work item matches its filters."}
                </td>
              </tr>
            )}
          </tbody>
          {data.totals && (
            <tfoot>
              <tr aria-label="All">
                <th scope="row" className={`${td} text-left text-body-xs-medium`}>
                  {data.rows_by === "project" ? "All projects" : "All work items"}
                </th>
                {data.columns.map((c) => (
                  <td key={c.id} className={`${td} text-right text-body-xs-medium tabular-nums`}>
                    {figure(data.totals?.[c.id] ?? (TIMES.has(c.id) ? null : 0), c.id)}
                  </td>
                ))}
              </tr>
            </tfoot>
          )}
        </table>
      </div>
      <Notes lines={[data.more > 0 && `${plural(data.more, "row")} more, with less to show, are not shown.`]} />
    </div>
  );
}

export function ListView({
  title,
  data,
  workspaceSlug,
}: {
  title: string;
  data: TData<"list">;
  workspaceSlug: string;
}) {
  return (
    <div className="flex min-h-0 flex-1 flex-col gap-1">
      {data.items.length && data.columns.length ? (
        <ListTable title={title} items={data.items} columns={data.columns} workspaceSlug={workspaceSlug} />
      ) : data.items.length ? (
        <ul aria-label={title} className="min-h-0 flex-1 overflow-auto">
          {data.items.map((item) => (
            <li key={item.id} aria-label={`${item.key} ${item.name}`} className="border-b border-subtle py-1.5">
              <Link
                href={`/${workspaceSlug}/browse/${item.key}/`}
                className="flex gap-2 text-body-sm-regular text-primary hover:underline"
              >
                <span className="shrink-0 text-tertiary">{item.key}</span>
                <span className="truncate">{item.name}</span>
              </Link>
              <p className={small}>
                {[
                  item.state?.name,
                  item.priority !== "none" && PRIORITY_LABELS[item.priority],
                  item.assignees.length ? item.assignees.join(", ") : "Unassigned",
                ]
                  .filter(Boolean)
                  .join(" · ")}
                {item.target_date && (
                  <span className={item.overdue ? "text-danger-primary" : undefined}>
                    {` · ${item.overdue ? "Overdue, due" : "Due"} ${renderFormattedDate(item.target_date) ?? item.target_date}`}
                  </span>
                )}
              </p>
            </li>
          ))}
        </ul>
      ) : (
        <p className={small}>No work item matches its filters.</p>
      )}
      {data.total > data.items.length && (
        <p className={small}>{`${fmt(data.items.length)} of ${fmt(data.total)} shown.`}</p>
      )}
    </div>
  );
}

export function LeaderboardView({ title, data }: { title: string; data: TData<"leaderboard"> }) {
  return (
    <div className="flex min-h-0 flex-1 flex-col gap-1">
      {data.people.length ? (
        <ol aria-label={title} className="min-h-0 flex-1 overflow-auto">
          {data.people.map((person, k) => (
            <li
              key={person.id}
              aria-label={`${person.name}: ${figure(person.value, data.measure)}`}
              className="flex items-center gap-2 border-b border-subtle py-1.5 text-body-sm-regular"
            >
              <span className="w-5 shrink-0 text-tertiary">{k + 1}</span>
              <span className="flex-1 truncate text-primary">{person.name}</span>
              <span className="text-primary tabular-nums">{figure(person.value, data.measure)}</span>
            </li>
          ))}
        </ol>
      ) : (
        <p className={small}>
          {data.measure === "average_time"
            ? "None of its members has a work item completed in the period."
            : "Its projects have no members to rank."}
        </p>
      )}
    </div>
  );
}

/** How the viewer's mean time stands against the team's: faster is good. */
function againstTeam(mine: number | null, team: number | null): { words: string; tone: string } {
  if (mine == null) return { words: "None of yours completed", tone: "text-tertiary" };
  if (team == null) return { words: "—", tone: "text-tertiary" };
  if (mine === team) return { words: "Same as the team", tone: "text-tertiary" };
  const faster = mine < team;
  return {
    words: `${faster ? "▼" : "▲"} ${duration(Math.abs(mine - team))} ${faster ? "faster" : "slower"}`,
    tone: toneFor(faster),
  };
}

/** Me and the team: the viewer's average time in progress beside the team's, for each stretch of days. */
export function TeamView({ title, data }: { title: string; data: TData<"team"> }) {
  return (
    <div className="flex min-h-0 flex-1 flex-col gap-1">
      <div className="min-h-0 flex-1 overflow-auto">
        <table aria-label={`${title}: your average time in progress and the team's`} className="w-full border-collapse">
          <thead>
            <tr>
              {["Period", "You", "Team", "You against the team"].map((h, k) => (
                <th key={h} scope="col" className={`${th} ${k ? "text-right" : ""}`}>
                  {h}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {data.rows.map((row) => {
              const against = againstTeam(row.mine, row.team);
              return (
                <tr key={row.days}>
                  <th scope="row" className={`${td} font-normal text-left`}>
                    {row.label}
                  </th>
                  <td className={`${td} text-right tabular-nums`} title={`Of ${plural(row.mine_count, "work item")}`}>
                    {figure(row.mine, "average_time")}
                  </td>
                  <td className={`${td} text-right tabular-nums`} title={`Of ${plural(row.team_count, "work item")}`}>
                    {figure(row.team, "average_time")}
                  </td>
                  {/* Not `td`: its text colour would win over the tone's. */}
                  <td className={`border-b border-subtle px-2 py-1 text-right text-body-xs-regular ${against.tone}`}>
                    {against.words}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}

/** A mean time against another, in a cell: "▼ 2m faster", "▲ 3m slower", "Same", or a dash with nothing to compare. */
function compared(mine: number | null, other: number | null): { words: string; tone: string } {
  if (mine == null || other == null) return { words: "—", tone: "text-tertiary" };
  if (mine === other) return { words: "Same", tone: "text-tertiary" };
  const faster = mine < other;
  return {
    words: `${faster ? "▼" : "▲"} ${duration(Math.abs(mine - other))} ${faster ? "faster" : "slower"}`,
    tone: toneFor(faster),
  };
}

const PEOPLE_COLUMNS = ["Average", "Against the team", "Against themselves"];

/** Each person and the team: a row a person, with their average time in progress in each stretch of days, against
 * the team's in it and against their own in the stretch just before. */
export function PeopleView({ title, data }: { title: string; data: TData<"people"> }) {
  const cellClass = "border-b border-subtle px-2 py-1 text-right text-body-xs-regular";
  return (
    <div className="flex min-h-0 flex-1 flex-col gap-1">
      {data.people.length === 0 ? (
        <p className={small}>Nobody has a work item completed in the last {data.periods.at(-1)?.days ?? 90} days.</p>
      ) : (
        <div className="min-h-0 flex-1 overflow-auto">
          <table
            aria-label={`${title}: each person's average time in progress, against the team and themselves`}
            className="w-full border-collapse"
          >
            <thead>
              <tr>
                <th scope="col" rowSpan={2} className={`${th} align-bottom`}>
                  Person
                </th>
                {data.periods.map((period) => (
                  <th
                    key={period.days}
                    scope="colgroup"
                    colSpan={PEOPLE_COLUMNS.length}
                    className={`${th} border-l text-center`}
                  >
                    {period.label} · team {figure(period.team, "average_time")}
                  </th>
                ))}
              </tr>
              <tr>
                {data.periods.flatMap((period) =>
                  PEOPLE_COLUMNS.map((column, k) => (
                    <th
                      key={`${period.days}-${column}`}
                      scope="col"
                      className={`${th} text-right ${k === 0 ? "border-l" : ""}`}
                    >
                      {column}
                    </th>
                  ))
                )}
              </tr>
            </thead>
            <tbody>
              {data.people.map((person) => (
                <tr key={person.id}>
                  <th scope="row" className={`${td} font-normal text-left whitespace-nowrap`}>
                    {person.name}
                  </th>
                  {person.periods.flatMap((cell, k) => {
                    const team = compared(cell.mine, data.periods[k]?.team ?? null);
                    const self = compared(cell.mine, cell.before);
                    return [
                      <td
                        key={`${cell.days}-mine`}
                        className={`${td} border-l text-right tabular-nums`}
                        title={`Of ${plural(cell.count, "work item")}`}
                      >
                        {figure(cell.mine, "average_time")}
                      </td>,
                      <td key={`${cell.days}-team`} className={`${cellClass} ${team.tone}`}>
                        {team.words}
                      </td>,
                      <td
                        key={`${cell.days}-self`}
                        className={`${cellClass} ${self.tone}`}
                        title={
                          cell.before == null
                            ? `None completed in the ${cell.days} days before`
                            : `${duration(cell.before)} in the ${cell.days} days before`
                        }
                      >
                        {self.words}
                      </td>,
                    ];
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <Notes lines={[data.more > 0 && `${plural(data.more, "person", "people")} more not shown.`]} />
    </div>
  );
}

/** "7 of 10" beside a bar of the share completed and its percent; a dash with nothing to complete. */
function Completion({ share }: { share: TTeamosModuleShare }) {
  if (share.percent == null) return <div className="text-right text-tertiary">—</div>;
  return (
    <div className="flex items-center justify-end gap-2">
      <div className="h-1.5 w-24 overflow-hidden rounded-full bg-layer-2" aria-hidden="true">
        <div
          className="h-full rounded-full"
          style={{ width: `${share.percent}%`, backgroundColor: groupColor("completed") }}
        />
      </div>
      <span className="w-10 text-right tabular-nums">{share.percent}%</span>
    </div>
  );
}

/** Modules by assignee: a row a module with how far it is, and under it a row for each person its work items are
 * assigned to. */
export function ModulesView({ title, data }: { title: string; data: TData<"modules"> }) {
  const number = `${td} text-right tabular-nums`;
  return (
    <div className="flex min-h-0 flex-1 flex-col gap-1">
      {data.modules.length === 0 ? (
        <p className={small}>There are no modules to show.</p>
      ) : (
        <div className="min-h-0 flex-1 overflow-auto">
          <table aria-label={`${title}: each module's completion, by assignee`} className="w-full border-collapse">
            <thead>
              <tr>
                <th scope="col" className={th}>
                  Module and assignee
                </th>
                <th scope="col" className={`${th} text-right`}>
                  Completed
                </th>
                <th scope="col" className={`${th} text-right`}>
                  Work items
                </th>
                <th scope="col" className={`${th} text-right`}>
                  Completion
                </th>
              </tr>
            </thead>
            {data.modules.map((module) => (
              <tbody key={module.id}>
                <tr className="bg-layer-1">
                  <th scope="rowgroup" className={`${td} text-left font-medium`}>
                    {module.name}
                  </th>
                  <td className={`${number} font-medium`}>{fmt(module.completed)}</td>
                  <td className={`${number} font-medium`}>{fmt(module.total)}</td>
                  <td className={`${td} font-medium`}>
                    <Completion share={module} />
                  </td>
                </tr>
                {module.people.map((person) => (
                  <tr key={person.id ?? "nobody"}>
                    <th scope="row" className={`${td} font-normal pl-6 text-left ${person.id ? "" : "text-tertiary"}`}>
                      {person.name}
                    </th>
                    <td className={number}>{fmt(person.completed)}</td>
                    <td className={number}>{fmt(person.total)}</td>
                    <td className={td}>
                      <Completion share={person} />
                    </td>
                  </tr>
                ))}
              </tbody>
            ))}
          </table>
        </div>
      )}
      <Notes lines={[data.more > 0 && `${plural(data.more, "module")} more not shown.`]} />
    </div>
  );
}

/** What a KPI widget says under its figures: the quarter, and the people whose scores the reader may not read. */
function KpiSaid({ data, more }: { data: TData<"kpi_score" | "kpi_scorecard" | "kpi_people">; more?: string | false }) {
  return (
    <Notes
      lines={[
        more,
        data.hidden_people > 0 &&
          `${plural(data.hidden_people, "person's scores are", "people's scores are")} not yours to read, and not counted here.`,
      ]}
    />
  );
}

/** KPI score: one weighted total for a quarter, with its mark, and the quarter before. */
export function KpiScoreView({ title, data }: { title: string; data: TData<"kpi_score"> }) {
  const shown = data.value == null ? "—" : `${data.value} of 2`;
  const change = data.value != null && data.before != null ? Math.round((data.value - data.before) * 100) / 100 : null;
  return (
    <div className="flex flex-col gap-1">
      <div className="flex flex-wrap items-center gap-2">
        <p className="text-h3-semibold text-primary tabular-nums" aria-label={`${title}: ${shown}, ${data.quarter}`}>
          {shown}
        </p>
        <MarkBadge mark={data.mark} words={data.marks} />
      </div>
      <p className={small}>
        {data.quarter}
        {data.people > 1 && ` · the mean of ${data.people} people`}
        {data.value == null && " · no marks yet"}
      </p>
      {data.compared && (
        <p className={small}>
          {data.before == null
            ? "No marks the quarter before."
            : `${change != null && change > 0 ? "+" : ""}${change ?? 0} on the quarter before (${points(data.before)}).`}
        </p>
      )}
      <KpiSaid data={data} />
    </div>
  );
}

/** KPI scorecard: a row a KPI of the form, with its weight, score and mark, and the total at the foot. */
export function KpiScorecardView({ title, data }: { title: string; data: TData<"kpi_scorecard"> }) {
  const number = `${td} text-right tabular-nums`;
  const whose = data.of.length === 1 ? data.of[0] : data.of.length ? `the mean of ${data.of.length} people` : "";
  return (
    <div className="flex min-h-0 flex-1 flex-col gap-1">
      <p className={small}>{[data.quarter, whose].filter(Boolean).join(" · ")}</p>
      {data.rows.length === 0 ? (
        <p className={small}>There are no KPIs to show.</p>
      ) : (
        <div className="min-h-0 flex-1 overflow-auto">
          <table
            aria-label={`${title}: each KPI's weight and score, ${data.quarter}`}
            className="w-full border-collapse"
          >
            <thead>
              <tr>
                {["KPI", "Group", "Goal", "Target"].map((label) => (
                  <th key={label} scope="col" className={th}>
                    {label}
                  </th>
                ))}
                {["Weight", "Points", "Weighted"].map((label) => (
                  <th key={label} scope="col" className={`${th} text-right`}>
                    {label}
                  </th>
                ))}
                <th scope="col" className={th}>
                  Mark
                </th>
              </tr>
            </thead>
            <tbody>
              {data.rows.map((row) => (
                <tr key={row.kpi_id}>
                  <th scope="row" className={`${td} font-normal text-left`}>
                    {row.name}
                  </th>
                  <td className={td}>{row.group}</td>
                  <td className={td}>{row.goal}</td>
                  <td className={td}>{row.target || "—"}</td>
                  <td className={number}>{row.weight}%</td>
                  <td className={number}>{points(row.points)}</td>
                  <td className={number}>{points(row.weighted)}</td>
                  <td className={td}>
                    <MarkBadge mark={row.mark} words={data.marks} />
                  </td>
                </tr>
              ))}
            </tbody>
            <tfoot>
              <tr className="bg-layer-1">
                <th scope="row" colSpan={5} className={`${td} text-left font-medium`}>
                  Total ({data.scored} of {data.rows.length} marked)
                </th>
                <td className={`${number} font-medium`} colSpan={2}>
                  {points(data.total)}
                </td>
                <td className={td}>
                  <MarkBadge mark={data.mark} words={data.marks} />
                </td>
              </tr>
            </tfoot>
          </table>
        </div>
      )}
      <KpiSaid data={data} />
    </div>
  );
}

/** KPI scores by person: a row a person, highest total first, with a bar, the mark and each group's part. */
export function KpiPeopleView({ title, data }: { title: string; data: TData<"kpi_people"> }) {
  const number = `${td} text-right tabular-nums`;
  const groups = [...new Set(data.rows.flatMap((row) => row.groups.map((g) => g.name)))];
  return (
    <div className="flex min-h-0 flex-1 flex-col gap-1">
      <p className={small}>{data.quarter}</p>
      {data.rows.length === 0 ? (
        <p className={small}>Nobody has a score to show.</p>
      ) : (
        <div className="min-h-0 flex-1 overflow-auto">
          <table aria-label={`${title}: each person's total, ${data.quarter}`} className="w-full border-collapse">
            <thead>
              <tr>
                <th scope="col" className={th}>
                  Person
                </th>
                <th scope="col" className={th}>
                  Role
                </th>
                <th scope="col" className={`${th} text-right`}>
                  Total
                </th>
                <th scope="col" className={th}>
                  Mark
                </th>
                {groups.map((name) => (
                  <th key={name} scope="col" className={`${th} text-right`}>
                    {name}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {data.rows.map((row) => (
                <tr key={row.id}>
                  <th scope="row" className={`${td} font-normal text-left`}>
                    {row.name}
                  </th>
                  <td className={td}>{row.role}</td>
                  <td className={td}>
                    <div className="flex items-center justify-end gap-2">
                      {/* The bar is full at 2 (exceeded), with 1 (met) half way. */}
                      <div className="h-1.5 w-24 overflow-hidden rounded-full bg-layer-2" aria-hidden="true">
                        <div
                          className="h-full rounded-full"
                          style={{ width: `${Math.min(100, (row.total / 2) * 100)}%`, backgroundColor: PALETTE[0] }}
                        />
                      </div>
                      <span className="w-14 text-right tabular-nums">{points(row.total)}</span>
                    </div>
                  </td>
                  <td className={td}>
                    <MarkBadge mark={row.mark} words={data.marks} />
                  </td>
                  {groups.map((name) => (
                    <td key={name} className={number}>
                      {points(row.groups.find((g) => g.name === name)?.value)}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <KpiSaid data={data} more={data.more > 0 && `${plural(data.more, "person")} more not shown.`} />
    </div>
  );
}

/** Goals: a row a goal with its target date, whether it was achieved, how far its work items are and the roles
 * involved. */
export function GoalsView({
  title,
  data,
  workspaceSlug,
}: {
  title: string;
  data: TData<"goals">;
  workspaceSlug: string;
}) {
  if (data.goals.length === 0) return null;
  return (
    <div className="min-h-0 flex-1 overflow-auto">
      <table aria-label={`${title}: each goal's progress and the roles involved`} className="w-full border-collapse">
        <thead>
          <tr>
            {["Goal", "Target date", "Status", "Progress", "Roles involved"].map((label) => (
              <th key={label} scope="col" className={th}>
                {label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {data.goals.map((goal) => (
            <tr key={goal.id}>
              <th scope="row" className={`${td} font-normal text-left`}>
                <Link
                  href={`/${workspaceSlug}/teamos/kpis/?part=goals&goal=${goal.id}`}
                  className="text-accent-primary hover:underline"
                >
                  {goal.name}
                </Link>
              </th>
              <td className={`${td} whitespace-nowrap`}>
                {goal.target_date ? renderFormattedDate(goal.target_date) : "—"}
              </td>
              <td className={td}>
                <GoalStatusBadge status={goal.status} />
              </td>
              <td className={td}>
                <GoalProgress progress={goal.progress} />
              </td>
              <td className={td}>
                <GoalRoles roles={goal.roles} />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
