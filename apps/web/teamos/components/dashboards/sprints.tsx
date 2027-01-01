/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { renderFormattedDate } from "@plane/utils";
import type { TTeamosWidgetData } from "@/teamos/types";

/** Sprints compared (sprint_widgets.sprints_data): a tile a stretch of time with its totals (two, side by side,
 * when two quarters are compared), then a row a sprint with its work items closed and open. */

type TData = Extract<TTeamosWidgetData, { kind: "sprints" }>;
type TGroup = TData["groups"][number];

const th = "border-b border-subtle px-2 py-1 text-left text-body-xs-medium text-secondary";
const td = "border-b border-subtle px-2 py-1 text-body-xs-regular text-primary";
const num = "text-right tabular-nums";
const small = "text-body-xs-regular text-tertiary";
const pct = (value: number | null) => (value == null ? "—" : `${value}%`);

function Totals({ group }: { group: TGroup }) {
  const t = group.totals;
  const figures = [
    ["Sprints", String(t.sprints)],
    ["Closed", `${t.closed} of ${t.total}`],
    ["Closed %", pct(t.percent)],
    ["Closed a sprint", t.closed_per_sprint == null ? "—" : String(t.closed_per_sprint)],
  ];
  return (
    <div className="flex min-w-0 flex-1 flex-col gap-1 rounded-md bg-layer-1 px-3 py-2">
      <p className="text-body-xs-medium text-secondary">{group.label}</p>
      <dl className="grid grid-cols-4 gap-2">
        {figures.map(([label, value]) => (
          <div key={label} className="flex flex-col">
            <dt className={small}>{label}</dt>
            <dd className="text-body-md-semibold text-primary tabular-nums">{value}</dd>
          </div>
        ))}
      </dl>
    </div>
  );
}

export function SprintsView({ title, data }: { title: string; data: TData }) {
  const rows = data.groups.flatMap((group) => group.sprints.map((sprint) => ({ group: group.label, sprint })));
  const more = data.groups.reduce((sum, group) => sum + group.more, 0);
  return (
    <div className="flex min-h-0 flex-1 flex-col gap-2">
      <div className="flex flex-wrap gap-2">
        {data.groups.map((group) => (
          <Totals key={group.label} group={group} />
        ))}
      </div>
      {rows.length === 0 ? (
        <p className={small}>No sprint ended in this time.</p>
      ) : (
        <div className="min-h-0 flex-1 overflow-auto">
          <table aria-label={`${title}: each sprint's work items closed and open`} className="w-full border-collapse">
            <thead>
              <tr>
                {data.mode === "quarters" && (
                  <th scope="col" className={th}>
                    Quarter
                  </th>
                )}
                <th scope="col" className={th}>
                  Sprint
                </th>
                <th scope="col" className={th}>
                  Dates
                </th>
                {["Work items", "Closed", "Open", "Closed %"].map((label) => (
                  <th key={label} scope="col" className={`${th} text-right`}>
                    {label}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map(({ group, sprint }) => (
                <tr key={sprint.id}>
                  {data.mode === "quarters" && <td className={td}>{group}</td>}
                  <th scope="row" className={`${td} text-left font-medium`}>
                    {sprint.name}
                    {sprint.running && <span className={`ml-1 ${small}`}>running</span>}
                  </th>
                  <td className={`${td} whitespace-nowrap text-secondary`}>
                    {renderFormattedDate(sprint.start)} – {renderFormattedDate(sprint.end)}
                  </td>
                  <td className={`${td} ${num}`}>{sprint.total}</td>
                  <td className={`${td} ${num}`}>{sprint.closed}</td>
                  <td className={`${td} ${num}`}>{sprint.open}</td>
                  <td className={`${td} ${num}`}>{pct(sprint.percent)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {more > 0 && <p className={small}>Only the latest 30 sprints of each are shown.</p>}
    </div>
  );
}
