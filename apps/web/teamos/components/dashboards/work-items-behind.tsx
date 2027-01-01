/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import Link from "next/link";
import useSWR from "swr";
import { STATE_GROUPS } from "@plane/constants";
import type { TStateGroups } from "@plane/types";
import { renderFormattedDate } from "@plane/utils";
import { StructureTable, cell } from "@/teamos/components/structure/common";
import { dashboardsService } from "@/teamos/services/dashboards.service";
import type { TTeamosWidgetItems } from "@/teamos/types";
import { Detail } from "./goal-progress";

/** Which figure of a widget was clicked: a bar's id, or a point's place on a line; nothing for a number. */
export type TElement = { bar?: string; point?: string };
/** Opens the work items behind a figure, in a dialog with this title. */
export type TOpenItems = (element: TElement, title: string) => void;

const small = "text-body-xs-regular text-tertiary";

/** What a dialog's table shows of a work item, whatever else the item carries. */
type TListed = {
  id: string;
  key: string;
  name: string;
  state: string | null;
  state_group: string | null;
  assignees: string[];
};

/** The work items of a dialog as a table, drawn as the Goals page lists those behind a mark: Work item (its name,
 * which is the link to it, with no ID), State (a dot in the colour of the state's group, the one the charts by
 * state draw it in), Assignees, and one more column the caller names. */
export function WorkItemsTable<T extends TListed>({
  workspaceSlug,
  items,
  when,
}: {
  workspaceSlug: string;
  items: T[];
  /** The last column: its heading, and what it says of a work item. */
  when: { head: string; of: (item: T) => string };
}) {
  return (
    <StructureTable head={["Work item", "State", "Assignees", when.head]} empty="No work item.">
      {items.map((item) => {
        const color = STATE_GROUPS[item.state_group as TStateGroups]?.color;
        return (
          <tr key={item.id}>
            <td className={cell}>
              <Link href={`/${workspaceSlug}/browse/${item.key}/`} className="text-accent-primary hover:underline">
                {item.name}
              </Link>
            </td>
            <td className={`${cell} whitespace-nowrap`}>
              {item.state ? (
                <span className="inline-flex items-center gap-1.5">
                  {color && (
                    <span
                      aria-hidden="true"
                      className="size-2 shrink-0 rounded-full"
                      style={{ backgroundColor: color }}
                    />
                  )}
                  {item.state}
                </span>
              ) : (
                "—"
              )}
            </td>
            <td className={`${cell} ${item.assignees.length ? "" : "text-tertiary"}`}>
              {item.assignees.length ? item.assignees.join(", ") : "Unassigned"}
            </td>
            <td className={`${cell} whitespace-nowrap`}>{when.of(item)}</td>
          </tr>
        );
      })}
    </StructureTable>
  );
}

/** A day as the tables show it. */
export const daySaid = (value: string | null) => (value ? (renderFormattedDate(value) ?? value) : "—");

/** One list of a dialog: what it holds and how many, then its table. The date beside each work item is when it
 * was completed when all of them are, and otherwise when it was created. */
function WorkItemGroup({
  workspaceSlug,
  group,
}: {
  workspaceSlug: string;
  group: TTeamosWidgetItems["groups"][number];
}) {
  const completed = group.work_items.length > 0 && group.work_items.every((item) => item.completed);
  return (
    <section aria-label={group.label} className="flex flex-col gap-2">
      <h3 className="text-body-sm-regular text-secondary">
        {group.label} · {group.total}
      </h3>
      <WorkItemsTable
        workspaceSlug={workspaceSlug}
        items={group.work_items}
        when={
          completed
            ? { head: "Completed", of: (item) => daySaid(item.completed) }
            : { head: "Created", of: (item) => daySaid(item.created) }
        }
      />
      {group.more > 0 && (
        <p className={small}>{`The ${group.work_items.length} newest of ${group.total} are shown.`}</p>
      )}
    </section>
  );
}

/** The dialog a click on a number, a bar or a point of a line opens: the work items that figure counts
 * (widget_items.py), for the person looking, each a link to the work item. */
export function WorkItemsBehind({
  workspaceSlug,
  dashboardId,
  widgetId,
  look,
  element,
  title,
  onClose,
}: {
  workspaceSlug: string;
  dashboardId: string;
  widgetId: string;
  look: Record<string, string>;
  element: TElement;
  title: string;
  onClose: () => void;
}) {
  const { data, error } = useSWR(
    `TEAMOS_WIDGET_ITEMS_${widgetId}_${JSON.stringify(look)}_${JSON.stringify(element)}`,
    () => dashboardsService.widgetItems(workspaceSlug, dashboardId, widgetId, { ...look, ...element })
  );
  return (
    <Detail title={title} onClose={onClose}>
      {error ? (
        <p role="alert" className="text-body-sm-regular text-danger-primary">
          The work items could not be listed: {(error as Error).message}
        </p>
      ) : !data ? (
        <p className="text-body-sm-regular text-tertiary">Listing…</p>
      ) : (
        data.groups.map((group) => <WorkItemGroup key={group.id} workspaceSlug={workspaceSlug} group={group} />)
      )}
    </Detail>
  );
}
