/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import Link from "next/link";
import { renderFormattedDate } from "@plane/utils";
import { PRIORITY_LABELS, plural } from "@/teamos/components/format";
import type { TTeamosListColumn, TTeamosListedItem, TTeamosWidgetData } from "@/teamos/types";
import type { TOpenItems } from "./work-items-behind";

const th = "border-b border-subtle px-2 py-1 text-left text-body-xs-medium text-secondary";
const td = "border-b border-subtle px-2 py-1.5 text-body-xs-regular text-primary";
const small = "text-body-xs-regular text-tertiary";

/** A count that asks for attention has a tint behind it as well as its column's name; a 0 stays quiet. */
const TONES = {
  danger: "bg-danger-subtle text-danger-primary",
  warning: "bg-warning-subtle text-warning-primary",
} as const;

type TChecklist = Extract<TTeamosWidgetData, { kind: "checklist" }>;

/** Several choice fields side by side (widget_checks.py): a row a field, a column a state of it, and in each cell
 * how many work items, which it opens. A dash is a field the column does not ask of, one with no date. */
export function ChecklistView({ title, data, onOpen }: { title: string; data: TChecklist; onOpen: TOpenItems }) {
  return (
    <div className="flex min-h-0 flex-1 flex-col gap-1">
      <div className="min-h-0 flex-1 overflow-auto">
        <table aria-label={title} className="w-full border-collapse">
          <thead>
            <tr>
              <td className={th} />
              {data.columns.map((c) => (
                <th key={c.id} scope="col" className={`${th} text-right`}>
                  {c.label}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {data.rows.map((row) => (
              <tr key={row.id}>
                <th scope="row" className={`${td} font-normal text-left`}>
                  {row.label}
                </th>
                {data.columns.map((c, n) => {
                  const count = row.cells[n];
                  return (
                    <td key={c.id} className={`${td} text-right tabular-nums`}>
                      {count ? (
                        <button
                          type="button"
                          className={`min-w-8 rounded-sm px-1.5 py-0.5 text-right hover:underline ${c.tone ? TONES[c.tone] : ""}`}
                          aria-label={`${row.label}, ${c.label}: ${count}, open its work items`}
                          onClick={() => onOpen({ bar: row.id, point: c.id }, `${row.label}: ${c.label}`)}
                        >
                          {count}
                        </button>
                      ) : (
                        <span className="px-1.5 text-tertiary">{count === null ? "–" : 0}</span>
                      )}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {data.notes.map((note) => (
        <p key={note} className={small}>
          {note}
        </p>
      ))}
    </div>
  );
}

/** What a column of a list says of one work item. */
function Value({ column, item }: { column: TTeamosListColumn; item: TTeamosListedItem }) {
  const value = item.values[column.id];
  if (column.type === "outstanding") {
    const left = (value as string[] | undefined) ?? [];
    if (!left.length) return <span className="text-tertiary">Nothing</span>;
    return (
      <span title={left.join(", ")}>
        {left.slice(0, 2).join(", ")}
        {left.length > 2 && <span className="text-tertiary">{` and ${left.length - 2} more`}</span>}
      </span>
    );
  }
  if (value == null || value === "") return <span className="text-tertiary">–</span>;
  if (column.type === "waiting") return <>{value === 0 ? "Today" : plural(Number(value), "day")}</>;
  if (column.type === "priority") return <>{PRIORITY_LABELS[String(value)] ?? value}</>;
  if (column.type === "due" || column.type === "date") {
    const day = renderFormattedDate(String(value)) ?? String(value);
    return <span className={column.type === "due" && item.overdue ? "text-danger-primary" : undefined}>{day}</span>;
  }
  return <>{value}</>;
}

/** The columns whose values are short and stay on one line. */
const ONE_LINE = new Set(["due", "date", "waiting", "priority"]);

/** The Work item list as a table: the work items and the columns chosen (widget_lists.py). */
export function ListTable({
  title,
  items,
  columns,
  workspaceSlug,
}: {
  title: string;
  items: TTeamosListedItem[];
  columns: TTeamosListColumn[];
  workspaceSlug: string;
}) {
  return (
    <div className="min-h-0 flex-1 overflow-auto">
      <table aria-label={title} className="w-full border-collapse">
        <thead>
          <tr>
            <th scope="col" className={th}>
              Work item
            </th>
            {columns.map((c) => (
              <th key={c.id} scope="col" className={`${th} whitespace-nowrap`}>
                {c.label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {items.map((item) => (
            <tr key={item.id} aria-label={`${item.key} ${item.name}`}>
              <th scope="row" className={`${td} font-normal text-left`}>
                <Link href={`/${workspaceSlug}/browse/${item.key}/`} className="text-accent-primary hover:underline">
                  {item.name}
                </Link>
              </th>
              {columns.map((c) => (
                <td key={c.id} className={ONE_LINE.has(c.type) ? `${td} whitespace-nowrap` : td}>
                  <Value column={c} item={item} />
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
