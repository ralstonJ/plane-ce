/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

/**
 * Plane's calendar by any date of the work items: the due date (Plane's own, and the default), the start date, a
 * date field of the project's templates, or when they were created, updated or completed. The choice is kept with
 * the calendar's other options, so each person has their own for a project, cycle or module, and a view its own.
 *
 * Marked lines in Plane's calendar use what is here: base-calendar-root.tsx makes it (useTeamosCalendar) and gives
 * it to the rest (withTeamosCalendar), header.tsx shows the choice, and the day, the card and "Add work item" ask it
 * what a day means. By a date that has a time, a week is drawn by the hour (calendar-hours.tsx). Moving a card changes the date chosen, and a work item added on a day gets it; Plane's own
 * record of when something happened is only shown.
 */

import type { ReactNode } from "react";
import { createContext, useContext, useEffect, useMemo, useState } from "react";
import { useParams } from "next/navigation";
import useSWR, { useSWRConfig } from "swr";
import { Button } from "@makeplane/propel/components/button";
import {
  Menu,
  MenuContent,
  MenuRadioGroup,
  MenuRadioItem,
  MenuSeparator,
  MenuTrigger,
} from "@makeplane/propel/components/menu";
import { ChevronDownOutline } from "@makeplane/propel/icons";
import { setToast } from "@plane/blocks/toast";
import type { TSupportedFilterTypeForUpdate } from "@plane/constants";
import { EIssueFilterType } from "@plane/constants";
import { useTranslation } from "@plane/i18n";
import type {
  IIssueDisplayFilterOptions,
  TGroupedIssues,
  TIssue,
  TIssueMap,
  TProjectIssuesSearchParams,
  TSupportedFilterForUpdate,
} from "@plane/types";
import { renderFormattedPayloadDate } from "@plane/utils";
import {
  DAY,
  DUE_DATE,
  onFieldsChanged,
  START_DATE,
  teamosCalendarDay,
} from "@/teamos/components/work-items/calendar-day";
import { cellKey } from "@/teamos/components/work-items/table-columns";
import { useLatest } from "@/teamos/hooks/use-latest";
import { toTeamosError } from "@/teamos/services/api.service";
import type { TTeamosWorkItemField } from "@/teamos/types";
import type { TTeamosCalendarDate } from "@/teamos/services/work-items.service";
import { TeamosWorkItemsService } from "@/teamos/services/work-items.service";

const service = new TeamosWorkItemsService();
/** Plane's record of when something happened: shown, never changed. */
const MOMENTS = ["created_at", "updated_at", "completed_at"] as const;
const LOOKED_UP = 100; // work items in one request for their values, as the server takes them

type TQuickAdd = (projectId: string | null | undefined, data: TIssue) => Promise<TIssue | undefined>;
type TChoice = { name: string; label: string };

/** Plane's own moment, or the id of a date and time field. */
export type TTeamosHours = { moment: (typeof MOMENTS)[number] } | { fieldId: string };

type TCalendar = {
  /** The date shown: the group of Plane's request and store. */
  name: string;
  /** The dates to choose from: those a work item is planned by, then when it was created, updated and completed. */
  planned: TChoice[];
  recorded: TChoice[];
  choose: (name: string) => void;
  /** Changes when the work items must be asked for again. */
  round: number;
  reload: () => void;
  canMove: boolean;
  canAdd: boolean;
  /** Why the work item may not be on that day, when Plane does not check it itself. */
  refusal: (issue: TIssue | undefined, day: string) => string | undefined;
  /** Moves a card; undefined for the due date, which Plane moves. */
  move: ((issueId: string, from: string, to: string) => Promise<void>) | undefined;
  /** Where the time of the date shown is read, when it has one: the week is then drawn by the hour. */
  hours: TTeamosHours | undefined;
  /** Moves a card to a time (HH:MM) of a day; false, with the reason shown, when it is refused. */
  moveTo: (issueId: string, day: string, time: string) => Promise<boolean>;
  /** What a work item added on a day starts with. */
  newWorkItem: (day: string) => Partial<TIssue>;
  quickAdd: (add: TQuickAdd | undefined) => TQuickAdd | undefined;
  /** Puts an existing work item on the day newWorkItem() gave; undefined for the due date. */
  put: (issueId: string, data: Partial<TIssue> | undefined) => Promise<void> | undefined;
  /** What "Add existing" searches for: the work items without the date. */
  without: Partial<TProjectIssuesSearchParams>;
};

const byDueDate: TCalendar = {
  name: DUE_DATE,
  planned: [],
  recorded: [],
  choose: () => {},
  round: 0,
  reload: () => {},
  canMove: true,
  canAdd: true,
  refusal: () => undefined,
  move: undefined,
  hours: undefined,
  moveTo: async () => false,
  newWorkItem: (day) => ({ target_date: day }),
  quickAdd: (add) => add,
  put: () => undefined,
  without: {},
};

const TeamosCalendar = createContext<TCalendar>(byDueDate);
export const useTeamosCalendarDate = () => useContext(TeamosCalendar);
/** A function, not an element around Plane's, so Plane's lines keep their indentation. */
export const withTeamosCalendar = (calendar: TCalendar, children: ReactNode) => (
  <TeamosCalendar value={calendar}>{children}</TeamosCalendar>
);

/** The reason in Plane's answer to a change it refused: {"error": …}, {"detail": …} or {field: [reason]}. */
function reasonOf(failure: unknown): string {
  const said = (failure ?? {}) as Record<string, unknown>;
  const first = [said.error, said.detail, said.message, ...Object.values(said).flat()].find(
    (value) => typeof value === "string" && value !== ""
  );
  return typeof first === "string" ? first : "Plane did not say why.";
}

/** The field's id in the group's name, written as the API's other answers write it. */
const fieldIdOf = (name: string) =>
  name.slice(DAY.length).replace(/^(.{8})(.{4})(.{4})(.{4})(.{12})$/, "$1-$2-$3-$4-$5");

type TStore = {
  /** Plane's update of a work item, which with shouldSync false changes only what the page holds. */
  updateIssue: (
    workspaceSlug: string,
    projectId: string,
    issueId: string,
    data: Partial<TIssue>,
    shouldSync?: boolean
  ) => Promise<void>;
  removeIssueFromList: (issueId: string) => void;
};

export function useTeamosCalendar({
  issues,
  issueMap,
  groupedIssueIds,
  displayFilters,
  updateFilters,
}: {
  issues: unknown;
  issueMap: TIssueMap;
  groupedIssueIds: TGroupedIssues;
  displayFilters: IIssueDisplayFilterOptions | undefined;
  updateFilters:
    | ((projectId: string, type: TSupportedFilterTypeForUpdate, filters: TSupportedFilterForUpdate) => Promise<void>)
    | undefined;
}): TCalendar {
  const { workspaceSlug, projectId } = useParams();
  const slug = workspaceSlug?.toString() ?? "";
  const project = projectId?.toString() ?? "";
  const { t } = useTranslation();
  const { mutate: refresh } = useSWRConfig();
  const [round, setRound] = useState(0);
  const { data: dates } = useSWR(
    slug && project ? `TEAMOS_CALENDAR_DATES_${slug}_${project}` : null,
    () => service.calendarDates(slug, project),
    { revalidateOnFocus: false }
  );
  const store = issues as TStore;
  const name = teamosCalendarDay(displayFilters) as string;
  const moment = MOMENTS.find((at) => name === DAY + at);
  const isField = name.startsWith(DAY) && !moment;
  const field: TTeamosCalendarDate | undefined = isField ? dates?.find((date) => date.name === name) : undefined;

  /** The work item on that day of the page's calendar, which Plane's store moves; nothing is sent. */
  const place = (issueId: string, day: string | null) => {
    if (issueMap[issueId]) void store.updateIssue(slug, project, issueId, { [name]: day } as Partial<TIssue>, false);
  };

  const choose = (next: string) =>
    void updateFilters?.(project, EIssueFilterType.DISPLAY_FILTERS, {
      calendar: { ...displayFilters?.calendar, teamos_date: next },
    });

  const put = async (issueId: string, day: string, time?: string) => {
    if (name === START_DATE) {
      try {
        await store.updateIssue(slug, project, issueId, { start_date: day });
      } catch (failure) {
        throw new Error(reasonOf(failure), { cause: failure });
      }
      return;
    }
    const before = (issueMap[issueId] as Record<string, unknown> | undefined)?.[name] as string | null | undefined;
    if (day !== before) place(issueId, day);
    try {
      await service.moveOnCalendar(slug, project, { date: name, work_item: issueId, day, time });
      void refresh(`TEAMOS_FIELDS_${slug}_${project}_${issueId}`); // "Fields" on its page and peek
      void refresh(cellKey(slug, project, issueId)); // its row in the table
    } catch (failure) {
      if (day !== before) place(issueId, before ?? null);
      throw toTeamosError(failure);
    }
  };

  /** A date changed in a work item's peek, over the calendar, moves its card. */
  const fieldsChanged = (issueId: string, fields: TTeamosWorkItemField[]) => {
    const changed = isField ? fields.find((one) => one.field_id === fieldIdOf(name)) : undefined;
    if (changed) place(issueId, typeof changed.value === "string" ? changed.value.slice(0, 10) : null);
  };

  // A work item made on this page comes back from Plane without its day, so its store has it under "None".
  const unplaced = name.startsWith(DAY)
    ? (groupedIssueIds["None"] ?? []).filter((id) => issueMap[id] && !(name in issueMap[id]) && !issueMap[id].tempId)
    : [];
  const placeThem = async (ids: string[]) => {
    if (moment) {
      ids.forEach((id) => place(id, renderFormattedPayloadDate(issueMap[id]?.[moment]) ?? null));
      return;
    }
    try {
      const { raw } = await service.columnValues(slug, project, ids);
      ids.forEach((id) => {
        const value = raw[id]?.[fieldIdOf(name)];
        place(id, typeof value === "string" ? value.slice(0, 10) : null);
      });
    } catch {
      // It is on its day when the calendar is next loaded.
    }
  };
  const unplacedIds = unplaced.slice(0, LOOKED_UP).join(",");
  // The date chosen is gone: its field was retired.
  const isGone = isField && dates !== undefined && field === undefined;

  const latest = useLatest({ choose, fieldsChanged, placeThem });
  useEffect(() => {
    if (isGone) latest.current.choose(DUE_DATE);
  }, [isGone, latest]);
  useEffect(() => onFieldsChanged((issueId, fields) => latest.current.fieldsChanged(issueId, fields)), [latest]);
  useEffect(() => {
    if (unplacedIds) void latest.current.placeThem(unplacedIds.split(","));
  }, [unplacedIds, latest]);

  const refusal: TCalendar["refusal"] = (issue, day) =>
    name === START_DATE && issue?.target_date && day > issue.target_date
      ? "Start date cannot be after the due date of the work item."
      : undefined;

  const moveTo = async (issueId: string, day: string, time?: string) => {
    try {
      await put(issueId, day, time);
      return true;
    } catch (failure) {
      setToast({ type: "error", title: "Work item not moved", message: (failure as Error).message });
      return false;
    }
  };

  const move = async (issueId: string, from: string, to: string) => {
    if (from !== to) await moveTo(issueId, to);
  };

  const newWorkItem = (day: string): Partial<TIssue> => {
    if (!field) return { [name]: day } as Partial<TIssue>;
    const values = { [field.key]: field.type === "datetime" ? `${day}T00:00` : day };
    return { [name]: day, teamos: { template_id: field.template_id, values } } as Partial<TIssue>;
  };

  const quickAdd: TCalendar["quickAdd"] = (add) =>
    add &&
    (async (toProject, data) => {
      try {
        return await add(toProject, data);
      } catch (failure) {
        store.removeIssueFromList(data.id); // the card Plane shows while it saves
        throw new Error(reasonOf(failure), { cause: failure });
      }
    });

  return useMemo(
    () => ({
      name,
      planned: [
        { name: DUE_DATE, label: t("common.order_by.due_date") },
        { name: START_DATE, label: t("common.order_by.start_date") },
        ...(dates ?? []).map((date) => ({ name: date.name, label: date.label })),
      ],
      recorded: [
        { name: DAY + "created_at", label: t("common.created_on") },
        { name: DAY + "updated_at", label: t("common.updated_on") },
        { name: DAY + "completed_at", label: t("common.completed_on") },
      ],
      choose,
      round,
      reload: () => setRound((now) => now + 1),
      canMove: !moment,
      canAdd: !moment && (!isField || !!field?.template_id),
      refusal,
      move: name === DUE_DATE ? undefined : move,
      hours: moment ? { moment } : field?.type === "datetime" ? { fieldId: fieldIdOf(name) } : undefined,
      moveTo,
      newWorkItem,
      quickAdd,
      put: (issueId, data) =>
        name === DUE_DATE ? undefined : put(issueId, (data as Record<string, string> | undefined)?.[name] ?? ""),
      without: name === DUE_DATE ? {} : { target_date: undefined, teamos_day_none: name },
    }),
    // The functions read only what is listed here, and Plane's observable maps, which are read when they run.
    // oxlint-disable-next-line react-hooks/exhaustive-deps
    [name, dates, field, moment, isField, round, slug, project, displayFilters, updateFilters, issues, issueMap, t]
  );
}

const items = (dates: TChoice[]) =>
  dates.map((date) => <MenuRadioItem key={date.name} value={date.name} label={date.label} closeOnClick />);

/** Which date the calendar shows the work items by, in its header beside Today. */
export function TeamosCalendarDatePicker() {
  const { name, planned, recorded, choose } = useTeamosCalendarDate();
  const [isOpen, setIsOpen] = useState(false);
  const shown = [...planned, ...recorded].find((date) => date.name === name);
  if (!shown) return null; // the company's dates are on their way
  return (
    <Menu open={isOpen} onOpenChange={setIsOpen}>
      <MenuTrigger
        render={
          <Button
            variant="secondary"
            size="md"
            stretch="auto"
            aria-label={`Date shown: ${shown.label}`}
            label={shown.label}
            icon={<ChevronDownOutline width={12} className={`transition-transform ${isOpen ? "rotate-180" : ""}`} />}
            iconPosition="end"
          />
        }
      />
      <MenuContent side="bottom" align="end" collisionPadding={12}>
        <MenuRadioGroup marker="radio" value={name} onValueChange={(value) => choose(String(value))}>
          {items(planned)}
          <MenuSeparator />
          {items(recorded)}
        </MenuRadioGroup>
      </MenuContent>
    </Menu>
  );
}
