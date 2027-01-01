/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

/**
 * A week of Plane's calendar by the hour (ADR 0049), when the date it shows has a time (calendar-dates.tsx): the
 * hours down the side, each card at its time, and the work items with no time in the "All day" row. A date and time
 * at 00:00 is one with no time, which is how a work item added on a day starts. Plane's calendar.tsx shows this from
 * marked lines instead of its own week; the cards, "Add work item" and what a day means are the same.
 */

import { useEffect, useEffectEvent, useRef, useState } from "react";
import { combine } from "@atlaskit/pragmatic-drag-and-drop/combine";
import { dropTargetForElements, monitorForElements } from "@atlaskit/pragmatic-drag-and-drop/element/adapter";
import { autoScrollForElements } from "@atlaskit/pragmatic-drag-and-drop-auto-scroll/element";
import { sortBy } from "lodash-es";
import { observer } from "mobx-react";
import { useParams } from "next/navigation";
import useSWR from "swr";
import { Popover, PopoverContent, PopoverTrigger } from "@makeplane/propel/components/popover";
import { DAYS_LIST, MONTHS_LIST } from "@plane/constants";
import { useTranslation } from "@plane/i18n";
import type { ICalendarWeek, TGroupedIssues, TIssue, TPaginationData } from "@plane/types";
import { cn, getOrderedDays, renderFormattedPayloadDate } from "@plane/utils";
import { CalendarIssueBlockRoot } from "@/components/issues/issue-layouts/calendar/issue-block-root";
import { CalendarQuickAddIssueActions } from "@/components/issues/issue-layouts/calendar/quick-add-issue-actions";
import type { TRenderQuickActions } from "@/components/issues/issue-layouts/list/list-view-types";
import { highlightIssueOnDrop } from "@/components/issues/issue-layouts/utils";
import { useIssueDetail } from "@/hooks/store/use-issue-detail";
import { useUser, useUserProfile } from "@/hooks/store/user";
import type { TTeamosHours } from "@/teamos/components/work-items/calendar-dates";
import { useTeamosCalendarDate } from "@/teamos/components/work-items/calendar-dates";
import { onFieldsChanged } from "@/teamos/components/work-items/calendar-day";
import type { TPlaced, TTimed } from "@/teamos/components/work-items/calendar-times";
import { minutesOf, placed, quarterOf, timeText } from "@/teamos/components/work-items/calendar-times";
import { TeamosWorkItemsService } from "@/teamos/services/work-items.service";

const service = new TeamosWorkItemsService();
const HOUR = 56; // the height of an hour: a card with its time over it
const HOURS = Array.from({ length: 24 }, (_, hour) => hour);
const MORNING = 7; // the hour at the top when the week opens, unless a card is earlier
const LOOKED_UP = 100; // work items in one request for their values, as the server takes them
const CARD = "data-teamos-timed-card";

type Props = {
  hours: TTeamosHours;
  week: ICalendarWeek | undefined;
  showWeekends: boolean;
  groupedIssueIds: TGroupedIssues;
  loadMoreIssues: (day: string) => void;
  getPaginationData: (day: string | undefined) => TPaginationData | undefined;
  getGroupIssueCount: (day: string | undefined) => number | undefined;
  quickActions: TRenderQuickActions;
  enableQuickIssueCreate?: boolean;
  disableIssueCreation?: boolean;
  quickAddCallback?: (projectId: string | null | undefined, data: TIssue) => Promise<TIssue | undefined>;
  addIssuesToView?: (issueIds: string[]) => Promise<unknown>;
  readOnly?: boolean;
  canEditProperties: (projectId: string | undefined) => boolean;
  isEpic?: boolean;
};

type TTimes = Record<string, string | null>;
type TDrop = { issueId: string; day: string; minutes: number; elementId: string };

/** The time of each work item: undefined while it is on its way, null when it has none. */
function useTimes(hours: TTeamosHours, ids: string[]) {
  const { workspaceSlug, projectId } = useParams();
  const slug = workspaceSlug?.toString() ?? "";
  const project = projectId?.toString() ?? "";
  const { data: user } = useUser();
  const {
    issue: { getIssueById },
  } = useIssueDetail();
  const fieldId = "fieldId" in hours ? hours.fieldId : undefined;
  // One being added is not on the server yet.
  const saved = sortBy(ids.filter((id) => !getIssueById(id)?.tempId));
  const { data, error, isLoading, mutate } = useSWR<TTimes, Error>(
    fieldId && saved.length > 0 ? `TEAMOS_CALENDAR_TIMES_${slug}_${project}_${fieldId}_${saved.join(",")}` : null,
    async () => {
      const parts = Array.from({ length: Math.ceil(saved.length / LOOKED_UP) }, (_, part) =>
        saved.slice(part * LOOKED_UP, (part + 1) * LOOKED_UP)
      );
      const answers = await Promise.all(parts.map((part) => service.columnValues(slug, project, part)));
      return Object.fromEntries(
        answers.flatMap(({ raw }) =>
          Object.entries(raw).map(([id, values]) => {
            const value = values[fieldId ?? ""];
            return [id, typeof value === "string" ? value : null];
          })
        )
      );
    },
    { keepPreviousData: true }
  );

  const change = (issueId: string, value: string | null) =>
    void mutate((now) => ({ ...now, [issueId]: value }), { revalidate: false });

  /** A time changed in a work item's peek, over the calendar, moves its card. */
  const fieldsChanged = useEffectEvent((issueId: string, value: unknown) =>
    change(issueId, typeof value === "string" ? value : null)
  );
  useEffect(
    () =>
      onFieldsChanged((issueId, fields) => {
        const field = fields.find((one) => one.field_id === fieldId);
        if (field) fieldsChanged(issueId, field.value);
      }),
    [fieldId]
  );

  const timeOf = (id: string): number | null | undefined => {
    if ("moment" in hours) {
      const at = getIssueById(id)?.[hours.moment];
      if (!at) return null;
      // The person's own time zone, as the day the server put it on.
      const zone = { timeZone: user?.user_timezone || undefined };
      return minutesOf(
        new Date(at).toLocaleTimeString("en-GB", { ...zone, hour: "2-digit", minute: "2-digit", hourCycle: "h23" })
      );
    }
    const value = data?.[id];
    if (value === undefined) return isLoading && saved.includes(id) ? undefined : null;
    return value === null ? null : minutesOf(value) || null;
  };
  return { timeOf, isLoading, error, valueOf: (id: string) => data?.[id] ?? null, change };
}

/** Makes the element take the cards; `at` is the time under a card held at that height of the page. */
function useDrop(day: string, at: (clientY: number) => number, onDrop: (drop: TDrop) => void) {
  const ref = useRef<HTMLDivElement | null>(null);
  const [over, setOver] = useState<number | undefined>();
  const { canMove } = useTeamosCalendarDate();
  const timeAt = useEffectEvent(at);
  const drop = useEffectEvent(onDrop);
  useEffect(() => {
    const element = ref.current;
    if (!element || !canMove) return;
    return dropTargetForElements({
      element,
      onDrag: ({ location }) => setOver(timeAt(location.current.input.clientY)),
      onDragLeave: () => setOver(undefined),
      onDrop: ({ source, location }) => {
        setOver(undefined);
        const issueId = source.data.id;
        if (typeof issueId !== "string") return;
        drop({ issueId, day, minutes: timeAt(location.current.input.clientY), elementId: source.element.id });
      },
    });
  }, [day, canMove]);
  return { ref, over };
}

type TCards = Pick<Props, "quickActions" | "canEditProperties" | "isEpic" | "readOnly">;

const Card = ({ id, cards, isListed = false }: { id: string; cards: TCards; isListed?: boolean }) => (
  <CalendarIssueBlockRoot
    issueId={id}
    quickActions={cards.quickActions}
    isDragDisabled={!!cards.readOnly || isListed}
    canEditProperties={cards.canEditProperties}
    isEpic={cards.isEpic}
  />
);

const Time = ({ minutes }: { minutes: number }) => (
  <span className="block h-4 truncate px-1 text-caption-sm-medium text-tertiary tabular-nums">{timeText(minutes)}</span>
);

function TimedCards({ card, cards }: { card: TPlaced; cards: TCards }) {
  const style = {
    top: (card.minutes / 60) * HOUR,
    left: card.half === 1 ? "50%" : 0,
    width: card.half === undefined ? "100%" : "50%",
  };
  return (
    <div
      {...{ [CARD]: "" }}
      // In half a day there is room for the name alone, so Plane's key before it (the one with a title) is left out.
      className={cn("absolute px-0.5", card.half !== undefined && "[&_a_span[title]]:hidden")}
      style={style}
    >
      <Time minutes={card.minutes} />
      {card.items.length === 1 ? (
        <Card id={card.items[0].id} cards={cards} />
      ) : (
        <Popover>
          <PopoverTrigger
            render={
              <button
                type="button"
                className="h-8 w-full truncate rounded-lg border border-subtle bg-layer-2 px-1 text-caption-md-medium text-secondary hover:bg-layer-2-hover"
              >
                +{card.items.length} more
              </button>
            }
          />
          <PopoverContent variant="rich" side="bottom" align="start" sideOffset={4}>
            <div className="vertical-scrollbar scrollbar-sm flex max-h-80 w-64 flex-col gap-1 overflow-y-auto p-2">
              {card.items.map((item) => (
                <div key={item.id}>
                  <Time minutes={item.minutes} />
                  <Card id={item.id} cards={cards} isListed />
                </div>
              ))}
            </div>
          </PopoverContent>
        </Popover>
      )}
    </div>
  );
}

/** One day beside the hours. */
const DayHours = observer(function DayHours(props: {
  day: string;
  label: string;
  isWeekend: boolean;
  timed: TTimed[];
  cards: TCards;
  held: () => number;
  onDrop: (drop: TDrop) => void;
}) {
  const { day, label, isWeekend, timed, cards, held, onDrop } = props;
  const { ref, over } = useDrop(
    day,
    (clientY) => quarterOf(((clientY - held() - (ref.current?.getBoundingClientRect().top ?? 0)) / HOUR) * 60),
    onDrop
  );
  return (
    <div
      ref={ref}
      role="group"
      aria-label={`${label}, by the hour`}
      className={cn("relative border-l-[0.5px] border-subtle-1", isWeekend && "bg-layer-1")}
    >
      {HOURS.map((hour) => (
        <div key={hour} className="border-b-[0.5px] border-subtle-1" style={{ height: HOUR }} />
      ))}
      {placed(timed).map((card) => (
        <TimedCards key={card.items[0].id} card={card} cards={cards} />
      ))}
      {over !== undefined && (
        <div
          className="pointer-events-none absolute inset-x-0 z-[1] border-t-2 border-accent-strong"
          style={{ top: (over / 60) * HOUR }}
        >
          <span className="absolute left-0 rounded-b-sm bg-accent-primary px-1 text-caption-sm-medium text-on-color tabular-nums">
            {over === 0 ? "All day" : timeText(over)}
          </span>
        </div>
      )}
    </div>
  );
});

/** The work items of a day with no time, where one is added. */
const AllDay = observer(function AllDay(
  props: Props & { day: string; label: string; isWeekend: boolean; ids: string[]; onDrop: (drop: TDrop) => void }
) {
  const { day, label, isWeekend, ids, onDrop, groupedIssueIds, readOnly, isEpic } = props;
  const { t } = useTranslation();
  const calendar = useTeamosCalendarDate();
  const { ref, over } = useDrop(day, () => 0, onDrop);
  const count = props.getGroupIssueCount(day);
  const hasMore = props.getPaginationData(day)?.nextPageResults ?? (groupedIssueIds[day]?.length ?? 0) < (count ?? 0);
  return (
    <div
      ref={ref}
      role="group"
      aria-label={`${label}, all day`}
      className={cn(
        "group vertical-scrollbar scrollbar-sm max-h-40 min-h-9 min-w-0 overflow-y-auto border-l-[0.5px] border-subtle-1",
        isWeekend ? "bg-layer-1" : "bg-surface-1",
        over !== undefined && "bg-layer-transparent-hover opacity-70"
      )}
    >
      {ids.map((id) => (
        <div key={id} className="relative px-0.5 pt-0.5">
          <Card id={id} cards={props} />
        </div>
      ))}
      {calendar.canAdd && props.enableQuickIssueCreate && !props.disableIssueCreation && !readOnly && (
        <div className="px-0.5 py-0.5">
          <CalendarQuickAddIssueActions
            prePopulatedData={calendar.newWorkItem(day)}
            quickAddCallback={props.quickAddCallback}
            addIssuesToView={props.addIssuesToView}
            isEpic={isEpic}
          />
        </div>
      )}
      {hasMore && (
        <button
          type="button"
          className="px-1.5 py-1 text-caption-sm-medium text-accent-primary hover:text-accent-secondary"
          onClick={() => props.loadMoreIssues(day)}
        >
          {t("common.load_more")}
        </button>
      )}
    </div>
  );
});

export const TeamosWeekHours = observer(function TeamosWeekHours(props: Props) {
  const { hours, week, showWeekends, groupedIssueIds } = props;
  const { data: profile } = useUserProfile();
  const calendar = useTeamosCalendarDate();
  const scroller = useRef<HTMLDivElement | null>(null);
  const grip = useRef(0); // how far below its top a card is held
  const hasScrolled = useRef(false);

  const days = getOrderedDays(Object.values(week ?? {}), (item) => item.date.getDay(), profile?.start_of_the_week)
    .map(({ date }) => ({ date, day: renderFormattedPayloadDate(date) ?? "", isWeekend: date.getDay() % 6 === 0 }))
    .filter(({ isWeekend }) => showWeekends || !isWeekend);
  const { timeOf, isLoading, error, valueOf, change } = useTimes(
    hours,
    days.flatMap(({ day }) => groupedIssueIds[day] ?? [])
  );
  const columns = days.map(({ date, day, isWeekend }) => {
    const weekday = Object.values(DAYS_LIST).find(({ value }) => (value as number) === date.getDay());
    const items = (groupedIssueIds[day] ?? []).map((id) => ({ id, minutes: timeOf(id) }));
    return {
      day,
      date,
      isWeekend,
      weekday: weekday?.shortTitle,
      label: `${weekday?.title} ${date.getDate()} ${MONTHS_LIST[date.getMonth() + 1].title}`,
      timed: items.filter((item): item is TTimed => typeof item.minutes === "number"),
      allDay: items.filter(({ minutes }) => minutes === null).map(({ id }) => id),
    };
  });
  const earliest = Math.min(MORNING * 60, ...columns.flatMap(({ timed }) => timed.map(({ minutes }) => minutes)));

  useEffect(() => {
    if (isLoading || hasScrolled.current || !scroller.current) return;
    hasScrolled.current = true;
    scroller.current.scrollTop = Math.floor(earliest / 60) * HOUR;
  }, [isLoading, earliest]);

  useEffect(() => {
    const element = scroller.current;
    if (!element) return;
    return combine(
      autoScrollForElements({ element }),
      monitorForElements({
        onDragStart: ({ source, location }) => {
          const card = source.element.closest(`[${CARD}]`) ?? source.element;
          grip.current = location.initial.input.clientY - card.getBoundingClientRect().top;
        },
      })
    );
  }, []);

  const drop = async ({ issueId, day, minutes, elementId }: TDrop) => {
    const before = valueOf(issueId);
    const value = `${day}T${timeText(minutes)}`;
    if (value === before) return;
    change(issueId, value);
    if (await calendar.moveTo(issueId, day, timeText(minutes))) highlightIssueOnDrop(elementId, false);
    else change(issueId, before);
  };

  const grid = { gridTemplateColumns: `3.5rem repeat(${columns.length}, minmax(0, 1fr))` };
  const today = new Date().toDateString();
  return (
    <div ref={scroller} className="vertical-scrollbar scrollbar-lg h-full w-full overflow-y-auto">
      <div className="sticky top-0 z-[2] border-b border-subtle bg-surface-1">
        <div className="grid" style={grid}>
          <div className="bg-layer-1" />
          {columns.map(({ day, date, weekday }) => (
            <div
              key={day}
              className="flex h-11 items-center justify-end gap-1.5 border-l-[0.5px] border-subtle-1 bg-layer-1 px-2 text-body-xs-medium"
            >
              {weekday}
              <span
                className={cn(
                  "flex h-5 min-w-5 items-center justify-center text-caption-sm-medium",
                  date.toDateString() === today && "rounded-full bg-accent-primary text-on-color"
                )}
              >
                {date.getDate()}
              </span>
            </div>
          ))}
        </div>
        <div className="grid" style={grid}>
          <div className="px-1.5 py-2 text-right text-caption-sm-regular text-tertiary">All day</div>
          {columns.map(({ day, label, isWeekend, allDay }) => (
            <AllDay
              key={day}
              {...props}
              day={day}
              label={label}
              isWeekend={isWeekend}
              ids={allDay}
              onDrop={(dropped) => void drop(dropped)}
            />
          ))}
        </div>
        {error && (
          <p role="alert" className="px-3 py-1.5 text-caption-md-regular text-danger-primary">
            The times could not be loaded, so every work item is under All day: {error.message}
          </p>
        )}
      </div>
      {/* The space under the last hour is for a card at its end. */}
      <div className="grid pb-6" style={grid}>
        <div>
          {HOURS.map((hour) => (
            <div key={hour} className="px-1.5 text-right" style={{ height: HOUR }}>
              <span className="text-caption-sm-regular text-tertiary tabular-nums">{timeText(hour * 60)}</span>
            </div>
          ))}
        </div>
        {columns.map(({ day, label, isWeekend, timed }) => (
          <DayHours
            key={day}
            day={day}
            label={label}
            isWeekend={isWeekend}
            timed={timed}
            cards={props}
            held={() => grip.current}
            onDrop={(dropped) => void drop(dropped)}
          />
        ))}
      </div>
    </div>
  );
});
