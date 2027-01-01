/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

/**
 * The template fields as columns of a project's table of work items (Plane's spreadsheet layout), after Plane's own
 * columns. Each person ticks the ones they want in the table's column menu; the server keeps the choice. A column's
 * heading sorts the table by it, as Plane's own do: the server orders the work items (order_by teamos_field__<id>). Marked
 * lines in spreadsheet-header.tsx, issue-row.tsx and spreadsheet-columns-toggle.tsx render them. The first of them
 * is the company goal, which every project has. Each is changed in its cell, as on the work item's page (a field
 * the work item does not have, and a person, are read). A table across
 * projects has none, since each project has its own fields.
 */

import { useParams } from "next/navigation";
import useSWR, { useSWRConfig } from "swr";
import { Icon } from "@makeplane/propel/components/icon";
import { Menu, MenuContent, MenuItem, MenuTrigger } from "@makeplane/propel/components/menu";
import {
  ChevronDownOutline,
  EraserOutline,
  SortAscendingOutline,
  SortDescendingOutline,
} from "@makeplane/propel/icons";
import { Row } from "@plane/blocks/layout";
import { setToast } from "@plane/blocks/toast";
import { useTranslation } from "@plane/i18n";
import type { IIssueDisplayFilterOptions, TIssueOrderByOptions } from "@plane/types";
import useLocalStorage from "@/hooks/use-local-storage";
import { toTeamosError } from "@/teamos/services/api.service";
import { goalsKey, kpisService } from "@/teamos/services/kpis.service";
import { TeamosWorkItemsService } from "@/teamos/services/work-items.service";
import type { TTeamosFieldColumn } from "@/teamos/types";
import { TeamosFieldValue } from "@/teamos/components/work-items/field-value";

const service = new TeamosWorkItemsService();
const AT_ONCE = 100; // work items in one request, as the server takes them
const PREFIX = "teamos:";
const GOAL = "goal"; // the company goal's column, where a field has its id (table_columns.py)
const KEPT = "kept"; // the goal a work item has when it is no longer among the open ones

export const cellKey = (workspaceSlug: string, projectId: string, issueId: string) =>
  `TEAMOS_CELLS_${workspaceSlug}_${projectId}_${issueId}`;

// ---- the rows' values, many in one request -----------------------------------------------------------------------
/** One row: each field's value as read (text) and as a form sends it back (raw: only the fields it has). */
type TValues = { text: Record<string, string>; raw: Record<string, string | boolean | null> };
type TWaiting = { issueId: string; done: (values: TValues) => void; failed: (reason: unknown) => void };
const waiting = new Map<string, TWaiting[]>();

async function load(workspaceSlug: string, projectId: string, rows: TWaiting[]) {
  try {
    const ids = [...new Set(rows.map((row) => row.issueId))];
    const { values, raw } = await service.columnValues(workspaceSlug, projectId, ids);
    rows.forEach((row) => row.done({ text: values[row.issueId] ?? {}, raw: raw[row.issueId] ?? {} }));
  } catch (failure) {
    rows.forEach((row) => row.failed(failure));
  }
}

/** One row's values. The rows that ask within a moment of each other (a screen of them) go in one request. */
function valuesOf(workspaceSlug: string, projectId: string, issueId: string): Promise<TValues> {
  return new Promise((done, failed) => {
    const key = `${workspaceSlug}/${projectId}`;
    const queue = waiting.get(key);
    if (queue) {
      queue.push({ issueId, done, failed });
      return;
    }
    waiting.set(key, [{ issueId, done, failed }]);
    setTimeout(() => {
      const rows = waiting.get(key) ?? [];
      waiting.delete(key);
      for (let at = 0; at < rows.length; at += AT_ONCE)
        void load(workspaceSlug, projectId, rows.slice(at, at + AT_ONCE));
    }, 30);
  });
}

// ---- the columns -------------------------------------------------------------------------------------------------
function useTableColumns() {
  const { workspaceSlug, projectId } = useParams();
  const slug = workspaceSlug?.toString() ?? "";
  const project = projectId?.toString() ?? "";
  const { data, mutate } = useSWR(
    slug && project ? `TEAMOS_TABLE_COLUMNS_${slug}_${project}` : null,
    () => service.columns(slug, project),
    { revalidateOnFocus: false }
  );
  const fields: TTeamosFieldColumn[] = data ?? [];
  return { slug, project, fields, shown: fields.filter((field) => field.shown), mutate };
}

/** The template fields in the table's column menu: what it offers, what is ticked, and a change of it. */
export function useTeamosColumnOptions() {
  const { slug, project, fields, shown, mutate } = useTableColumns();
  const keyOf = (field: TTeamosFieldColumn): `teamos:${string}` => `${PREFIX}${field.field_id}`;

  const change = async (nextKeys: string[]) => {
    const wanted = new Set(nextKeys);
    const next = fields.map((field) => ({ ...field, shown: wanted.has(keyOf(field)) }));
    if (next.every((field, at) => field.shown === fields[at].shown)) return;
    const ids = next.filter((field) => field.shown).map((field) => field.field_id);
    try {
      await mutate(service.showColumns(slug, project, ids), {
        optimisticData: next,
        rollbackOnError: true,
        revalidate: false,
      });
    } catch (failure) {
      setToast({ type: "error", title: "Columns not changed", message: toTeamosError(failure).message });
    }
  };

  return {
    options: fields.map((field) => ({ key: keyOf(field), label: field.label, icon: undefined })),
    selected: shown.map(keyOf),
    change: (nextKeys: string[]) => void change(nextKeys),
  };
}

// ---- a column's heading, which sorts by it -----------------------------------------------------------------------
/** The two ends of a field's order, as its menu names them: "A → Z". */
const ENDS: Record<TTeamosFieldColumn["type"], [string, string]> = {
  text: ["A", "Z"],
  choice: ["A", "Z"],
  person: ["A", "Z"],
  number: ["Low", "High"],
  date: ["Old", "New"],
  datetime: ["Old", "New"],
  checkbox: ["No", "Yes"],
};
const NO_ORDER: TIssueOrderByOptions = "-created_at";

type THeaderProps = {
  displayFilters: IIssueDisplayFilterOptions;
  handleDisplayFilterUpdate: (data: Partial<IIssueDisplayFilterOptions>) => void;
};

function HeaderCell({
  field,
  displayFilters,
  handleDisplayFilterUpdate,
}: THeaderProps & { field: TTeamosFieldColumn }) {
  const { t } = useTranslation();
  // What Plane's own headings keep, so only one column at a time shows as the sorted one.
  const { setValue: setSelectedMenuItem } = useLocalStorage("spreadsheetViewSorting", "");
  const { setValue: setActiveSortingProperty } = useLocalStorage("spreadsheetViewActiveSortingProperty", "");
  const column = `${PREFIX}${field.field_id}`;
  // The server takes this as Plane's order_by (apps/api/plane/teamos/table_columns.py, order_by_field).
  const ascending = `teamos_field__${field.field_id}` as TIssueOrderByOptions;
  const descending = `-teamos_field__${field.field_id}` as TIssueOrderByOptions;
  const current = displayFilters.order_by;
  const [first, last] = ENDS[field.type];

  const orderBy = (order: TIssueOrderByOptions) => {
    handleDisplayFilterUpdate({ order_by: order });
    setSelectedMenuItem(`${order}_${column}`);
    setActiveSortingProperty(order === NO_ORDER ? "" : column);
  };

  return (
    <th
      className="h-11 min-w-36 items-center border-r-[0.5px] border-b-[0.5px] border-subtle bg-layer-1 py-1 text-body-xs-medium nth-last-2:border-r-0"
      tabIndex={0}
    >
      <Menu>
        <MenuTrigger
          render={
            <button type="button" tabIndex={-1} className="clickable w-full">
              <Row className="flex w-full cursor-pointer items-center justify-between gap-1.5 py-2 text-body-xs-regular text-secondary hover:text-primary">
                <span className="truncate">{field.label}</span>
                <div className="ml-3 flex items-center">
                  {current === ascending && <SortDescendingOutline className="h-3 w-3" />}
                  {current === descending && <SortAscendingOutline className="h-3 w-3" />}
                  <ChevronDownOutline className="h-3 w-3" aria-hidden="true" />
                </div>
              </Row>
            </button>
          }
        />
        <MenuContent side="bottom" align="start">
          <MenuItem
            icon={<Icon icon={SortDescendingOutline} />}
            label={`${first} → ${last}`}
            selected={current === ascending}
            onClick={() => orderBy(ascending)}
          />
          <MenuItem
            icon={<Icon icon={SortAscendingOutline} />}
            label={`${last} → ${first}`}
            selected={current === descending}
            onClick={() => orderBy(descending)}
          />
          {(current === ascending || current === descending) && (
            <MenuItem
              icon={<Icon icon={EraserOutline} />}
              label={t("common.actions.clear_sorting")}
              onClick={() => orderBy(NO_ORDER)}
            />
          )}
        </MenuContent>
      </Menu>
    </th>
  );
}

export function TeamosHeaderCells(props: THeaderProps) {
  const { shown } = useTableColumns();
  return (
    <>
      {shown.map((field) => (
        <HeaderCell key={field.field_id} field={field} {...props} />
      ))}
    </>
  );
}

export function TeamosFieldCells({ issueId }: { issueId: string }) {
  const { slug, project, shown } = useTableColumns();
  const { data, mutate } = useSWR(
    shown.length > 0 ? cellKey(slug, project, issueId) : null,
    () => valuesOf(slug, project, issueId),
    { revalidateOnFocus: false }
  );
  const { mutate: refresh } = useSWRConfig();
  const text = data?.text ?? {};
  const raw = data?.raw ?? {};

  const save = async (field: TTeamosFieldColumn, value: string | boolean | null) => {
    try {
      const fields = await service.change(slug, project, issueId, { [field.key]: value });
      const next: TValues = { text: { ...text }, raw: { ...raw } };
      fields.forEach((f) => {
        next.text[f.field_id] = f.text;
        next.raw[f.field_id] = f.value;
      });
      await mutate(next, { revalidate: false });
      void refresh(`TEAMOS_FIELDS_${slug}_${project}_${issueId}`); // "Fields" on its page and peek
    } catch (failure) {
      setToast({ type: "error", title: `${field.label} not saved`, message: toTeamosError(failure).message });
      await mutate();
    }
  };

  const cell = (field: TTeamosFieldColumn) => {
    const said = text[field.field_id] ?? "";
    if (field.field_id === GOAL)
      return (
        <GoalCell
          slug={slug}
          project={project}
          issueId={issueId}
          name={said}
          saved={(name) => void mutate({ text: { ...text, [GOAL]: name }, raw }, { revalidate: false })}
        />
      );
    // Changed here when the work item has the field (it was made from a template with it); a person is read.
    if (field.field_id in raw && field.type !== "person")
      return (
        // oxlint-disable-next-line jsx-a11y/no-static-element-interactions, jsx-a11y/click-events-have-key-events
        <div className="w-full" onClick={(event) => event.stopPropagation()}>
          <TeamosFieldValue
            field={{ ...field, value: raw[field.field_id], text: said }}
            disabled={false}
            save={(value) => save(field, value)}
          />
        </div>
      );
    return (
      <span className="truncate" title={said || undefined}>
        {said}
      </span>
    );
  };

  return (
    <>
      {shown.map((field) => (
        <td
          key={field.field_id}
          tabIndex={0}
          className="h-11 max-w-72 min-w-36 border-r-[0.5px] border-subtle text-body-xs-regular nth-last-2:border-r-0"
        >
          <Row className="flex h-11 w-full items-center border-b-[0.5px] border-subtle group-[.selected-issue-row]:bg-accent-primary/5 hover:bg-layer-transparent-hover group-[.selected-issue-row]:hover:bg-accent-primary/10">
            {cell(field)}
          </Row>
        </td>
      ))}
    </>
  );
}

/**
 * The company goal of one row, changed in place: "None" or one of the company's open goals, as on the work
 * item's page. The server says why when the person may not change this work item.
 */
function GoalCell({
  slug,
  project,
  issueId,
  name,
  saved,
}: {
  slug: string;
  project: string;
  issueId: string;
  name: string;
  saved: (name: string) => void;
}) {
  const { data, mutate: refreshGoals } = useSWR(slug ? goalsKey(slug) : null, () => kpisService.goals(slug), {
    revalidateOnFocus: false,
  });
  const open = (data?.goals ?? []).filter((goal) => goal.status === "open");
  const current = open.find((goal) => goal.name === name);

  const save = async (goalId: string) => {
    try {
      const answer = await kpisService.setWorkItemGoal(slug, project, issueId, goalId || null);
      saved(answer.goal?.name ?? "");
      void refreshGoals();
    } catch (failure) {
      setToast({ type: "error", title: "Company goal not saved", message: toTeamosError(failure).message });
    }
  };

  return (
    <select
      aria-label="Company goal"
      className="h-8 w-full cursor-pointer truncate rounded-md border border-transparent bg-transparent text-body-xs-regular text-primary hover:border-subtle focus:border-accent-strong focus:outline-none"
      value={current?.id ?? (name ? KEPT : "")}
      onClick={(event) => event.stopPropagation()}
      onChange={(event) => {
        if (event.target.value !== KEPT) void save(event.target.value);
      }}
    >
      <option value="">None</option>
      {name && !current && <option value={KEPT}>{name}</option>}
      {open.map((goal) => (
        <option key={goal.id} value={goal.id}>
          {goal.name}
        </option>
      ))}
    </select>
  );
}
