/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import Link from "next/link";
import { Menu, MenuContent, MenuItem, MenuTrigger } from "@makeplane/propel/components/menu";
import { MoreHorizontalOutline } from "@makeplane/propel/icons";
import { setToast } from "@plane/blocks/toast";
import { STATE_GROUPS } from "@plane/constants";
import { toTeamosError } from "@/teamos/services/api.service";
import type {
  TTeamosGoal,
  TTeamosGoalState,
  TTeamosGoalStatus,
  TTeamosKpiLibrary,
  TTeamosKpiMark,
  TTeamosMarkedPerson,
} from "@/teamos/types";

export const MARK_WORDS: Record<TTeamosKpiMark, string> = {
  exceeded: "Exceeded",
  met: "Met",
  not_met: "Not met",
};
export const MARK_KEYS: TTeamosKpiMark[] = ["not_met", "met", "exceeded"];

const MARK_CLASSES: Record<TTeamosKpiMark, string> = {
  exceeded: "border-success-primary text-success-primary",
  met: "border-accent-strong text-accent-primary",
  not_met: "border-danger-primary text-danger-primary",
};

/** A total on the scale from 0 to 2 ("1.3"), or a dash while there is no mark. */
export const points = (value: number | null | undefined) => (value == null ? "—" : String(value));

/** A mark as a badge: not met, met or exceeded. Nothing while there is no mark. */
export function MarkBadge({
  mark,
  words = MARK_WORDS,
}: {
  mark: TTeamosKpiMark | null;
  words?: Record<string, string>;
}) {
  if (!mark) return null;
  return (
    <span className={`rounded-full border px-2 py-0.5 text-body-xs-medium whitespace-nowrap ${MARK_CLASSES[mark]}`}>
      {words[mark] ?? MARK_WORDS[mark]}
    </span>
  );
}

/** The people of a goal, a dot a person: green once they met or exceeded it, red when they did not, a ring while
 * they have no mark. A dot says who and which mark, and opens the person on the Performance tab. */
export function MarkDots({
  workspaceSlug,
  people,
  words = MARK_WORDS,
}: {
  workspaceSlug: string;
  people?: TTeamosMarkedPerson[];
  words?: Record<string, string>;
}) {
  if (!people?.length) return <span className="text-body-xs-regular whitespace-nowrap text-tertiary">Nobody yet</span>;
  return (
    <ul aria-label="People and their marks" className="flex flex-wrap gap-1.5">
      {people.map((person) => {
        const said = `${person.name} · ${person.mark ? (words[person.mark] ?? MARK_WORDS[person.mark]) : "No mark yet"}`;
        return (
          <li key={person.id} className="flex">
            <Link
              href={`/${workspaceSlug}/teamos/kpis/?part=results&person=${person.id}`}
              title={said}
              aria-label={said}
              className={`size-3 rounded-full hover:opacity-70 ${
                person.mark ? `bg-current ${DOT_TEXT[person.mark]}` : "border-[1.5px] border-strong"
              }`}
            />
          </li>
        );
      })}
    </ul>
  );
}

const DOT_TEXT: Record<TTeamosKpiMark, string> = {
  exceeded: "text-success-primary",
  met: "text-success-primary",
  not_met: "text-danger-primary",
};

const STATE_CLASSES: Record<TTeamosGoalState, string> = {
  on_track: "border-success-primary text-success-primary",
  at_risk: "border-warning-primary text-warning-primary",
  behind: "border-danger-primary text-danger-primary",
  no_marks: "border-subtle text-tertiary",
};

/** The bar on the left edge of a goal's row, by how the goal is going: green, amber, red, or grey with no marks. */
export const STATE_BAR: Record<TTeamosGoalState, string> = {
  on_track: "text-success-primary",
  at_risk: "text-warning-primary",
  behind: "text-danger-primary",
  no_marks: "text-tertiary opacity-30",
};

/** How a company goal is going, in a word, from the marks of its people. */
export function GoalStateBadge({ state, words }: { state: TTeamosGoalState; words: Record<string, string> }) {
  return (
    <span className={`rounded-full border px-2 py-0.5 text-body-xs-medium whitespace-nowrap ${STATE_CLASSES[state]}`}>
      {words[state] ?? state}
    </span>
  );
}

/** What each tab of the Goals page is given: the library, and how to keep the library a change answered with. */
export type TKpiTabProps = {
  workspaceSlug: string;
  library: TTeamosKpiLibrary;
  onChanged: (next: TTeamosKpiLibrary) => void;
};

/** A change from a button: a toast says what was done, or the real reason it was refused. */
export async function attempt<T>(change: () => Promise<T>, done: string): Promise<T | null> {
  try {
    const answer = await change();
    setToast({ type: "success", title: done });
    return answer;
  } catch (failure) {
    setToast({ type: "error", title: "Not saved", message: toTeamosError(failure).message });
    return null;
  }
}

export const GOAL_STATUS_WORDS: Record<TTeamosGoalStatus, string> = {
  open: "Open",
  achieved: "Achieved",
  missed: "Missed",
};

const GOAL_STATUS_CLASSES: Record<TTeamosGoalStatus, string> = {
  open: "border-accent-strong text-accent-primary",
  achieved: "border-success-primary text-success-primary",
  missed: "border-danger-primary text-danger-primary",
};

/** Whether a goal is open, achieved or missed, as a badge. */
export function GoalStatusBadge({ status }: { status: TTeamosGoalStatus }) {
  return (
    <span
      className={`rounded-full border px-2 py-0.5 text-body-xs-medium whitespace-nowrap ${GOAL_STATUS_CLASSES[status]}`}
    >
      {GOAL_STATUS_WORDS[status]}
    </span>
  );
}

/** How far a goal is: a bar and "3 of 5 · 60%"; with no work items linked, that it has none. */
export function GoalProgress({ progress }: { progress: TTeamosGoal["progress"] }) {
  const hidden = progress.hidden > 0 ? ` · ${progress.hidden} more you may not open` : "";
  if (progress.percent == null) {
    return <span className="text-body-xs-regular text-tertiary">No work items linked{hidden}</span>;
  }
  return (
    <div className="flex items-center gap-2">
      <div className="h-1.5 w-24 flex-shrink-0 overflow-hidden rounded-full bg-layer-2" aria-hidden="true">
        <div
          className="h-full rounded-full"
          style={{ width: `${progress.percent}%`, backgroundColor: STATE_GROUPS.completed.color }}
        />
      </div>
      <span className="text-body-xs-regular whitespace-nowrap text-primary tabular-nums">
        {progress.completed} of {progress.total} · {progress.percent}%
      </span>
      {hidden && <span className="text-body-xs-regular text-tertiary">{hidden.slice(3)}</span>}
    </div>
  );
}

const chip = "rounded-sm bg-layer-2 px-1.5 py-0.5 text-body-xs-regular whitespace-nowrap text-secondary";

/** The roles involved in a goal, as chips: "Claims Handler · 3". */
export function GoalRoles({ roles }: { roles: TTeamosGoal["roles"] }) {
  if (roles.length === 0) return <span className="text-body-xs-regular text-tertiary">—</span>;
  return (
    <div className="flex flex-wrap gap-1">
      {roles.map((role) => (
        <span
          key={role.id ?? "none"}
          title={role.names.join(", ") || undefined}
          className="rounded-sm bg-layer-2 px-1.5 py-0.5 text-body-xs-regular whitespace-nowrap text-secondary"
        >
          {role.name} · {role.work_items}
        </span>
      ))}
    </div>
  );
}

/** The actions of a row behind one "more" button, so a list stays a list. */
export function RowMenu({
  label,
  items,
}: {
  label: string;
  items: { label: string; danger?: boolean; onClick: () => void }[];
}) {
  return (
    <Menu>
      <MenuTrigger
        render={
          <button
            type="button"
            aria-label={label}
            className="flex size-7 flex-shrink-0 items-center justify-center rounded-md text-tertiary hover:bg-layer-1 hover:text-primary"
          >
            <MoreHorizontalOutline className="size-4" aria-hidden="true" />
          </button>
        }
      />
      <MenuContent side="bottom" align="end">
        {items.map((item) => (
          <MenuItem
            key={item.label}
            label={item.label}
            variant={item.danger ? "danger" : "neutral"}
            onClick={item.onClick}
          />
        ))}
      </MenuContent>
    </Menu>
  );
}

/** How an individual goal is marked, in a word: "By hand", or "Automatic" with the measure as its tooltip. */
export function HowTag({ measured, how }: { measured: boolean; how: string }) {
  return (
    <span title={measured ? how : undefined} className={`${chip} ${measured ? "" : "text-tertiary"}`}>
      {measured ? "Automatic" : "By hand"}
    </span>
  );
}
