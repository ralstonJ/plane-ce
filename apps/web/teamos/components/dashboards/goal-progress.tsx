/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { useState } from "react";
import type { ReactNode } from "react";
import Link from "next/link";
import { Button } from "@makeplane/propel/components/button";
import {
  Dialog,
  DialogActions,
  DialogBody,
  DialogContent,
  DialogHeader,
  DialogHeading,
  DialogMain,
  DialogTitle,
} from "@makeplane/propel/components/dialog";
import { plural } from "@/teamos/components/format";
import { MarkBadge } from "@/teamos/components/kpis/common";
import type { TTeamosWidgetData } from "@/teamos/types";

/** Company goals progress (kpi_widgets.progress_data): three figures, then a row a company goal with a bar of how
 * the people working towards it did in the quarter. Every figure and every row opens a dialog with what is behind
 * it; the rows came with the widget's figures, so nothing is asked for again. */

type TData = Extract<TTeamosWidgetData, { kind: "goal_progress" }>;
type TGoal = TData["goals"][number];
type TPerson = TData["people"][number];
type TState = TGoal["state"];
/** What the dialog is open on. */
type TOpen = { goal: string } | { list: "goals" | "meeting" | "unmarked" } | null;

// Quiet colours: one green in two strengths, a soft red, and a grey that works on a light or dark page.
const SEGMENTS = [
  { key: "exceeded", color: "#3E9B80" },
  { key: "met", color: "#A9DCCB" },
  { key: "not_met", color: "#E9A9A6" },
  { key: "none", color: "rgba(128, 128, 128, 0.22)" },
] as const;
const STATE_COLORS: Record<TState, string> = {
  on_track: "#3E9B80",
  at_risk: "#D9A441",
  behind: "#D9736F",
  no_marks: "rgba(128, 128, 128, 0.5)",
};
const small = "text-body-xs-regular text-tertiary";
const tile = "flex flex-col rounded-md px-2 py-1 text-left hover:bg-layer-1";
const metUp = (person: { mark: string | null }) => person.mark === "met" || person.mark === "exceeded";

/** Where a goal stands: a dot of its colour and the words, in the text's own colour. */
function StateBadge({ state, words }: { state: TState; words: TData["states"] }) {
  return (
    <span className="flex items-center gap-1.5 text-body-xs-regular whitespace-nowrap text-secondary">
      <span className="size-2 rounded-full" style={{ background: STATE_COLORS[state] }} />
      {words[state]}
    </span>
  );
}

/** The marks of a company goal's people as one bar, with what each part is for a screen reader. */
function MarkBar({ goal, words }: { goal: TGoal; words: Record<string, string> }) {
  const said = SEGMENTS.filter((s) => goal.counts[s.key] > 0)
    .map((s) => `${goal.counts[s.key]} ${(words[s.key] ?? "no mark yet").toLowerCase()}`)
    .join(", ");
  return (
    <div
      role="img"
      aria-label={said || "Nobody holds a goal under it"}
      className="flex h-1.5 gap-px overflow-hidden rounded-full"
    >
      {SEGMENTS.filter((s) => goal.counts[s.key] > 0).map((s) => (
        <span key={s.key} className="h-full" style={{ flex: goal.counts[s.key], background: s.color }} />
      ))}
      {!said && <span className="h-full flex-1" style={{ background: SEGMENTS[3].color }} />}
    </div>
  );
}

/** "5 of 7 met"; nothing while nobody is marked, as the state says so. */
function summary(goal: TGoal) {
  const total = goal.people.length;
  if (total === 0 || goal.counts.none === total) return "";
  return `${goal.counts.met + goal.counts.exceeded} of ${total} met`;
}

function Legend({ words }: { words: Record<string, string> }) {
  return (
    <div className="flex flex-wrap gap-3">
      {SEGMENTS.map((s) => (
        <span key={s.key} className={`flex items-center gap-1 ${small}`}>
          <span className="size-2 rounded-full" style={{ background: s.color }} />
          {words[s.key] ?? "No mark yet"}
        </span>
      ))}
    </div>
  );
}

/** A dialog that only shows: a title, what is behind a figure, and Close. */
export function Detail({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  return (
    <Dialog open onOpenChange={(isOpen) => !isOpen && onClose()}>
      <DialogContent size="md">
        <DialogMain>
          <DialogHeader>
            <DialogHeading>
              <DialogTitle>{title}</DialogTitle>
            </DialogHeading>
          </DialogHeader>
          <DialogBody tabIndex={0}>
            <div className="flex flex-col gap-3">{children}</div>
          </DialogBody>
        </DialogMain>
        <DialogActions>
          <Button variant="secondary" size="md" stretch="auto" onClick={onClose} label="Close" />
        </DialogActions>
      </DialogContent>
    </Dialog>
  );
}

/** A person's name, which opens their results on the Goals page. */
function PersonLink({ person, workspaceSlug }: { person: { id: string; name: string }; workspaceSlug: string }) {
  return (
    <Link
      href={`/${workspaceSlug}/teamos/kpis/?part=results&person=${person.id}`}
      className="text-body-sm-medium text-accent-primary hover:underline"
    >
      {person.name}
    </Link>
  );
}

/** A person's mark, or that they have none. */
function Mark({ mark, words }: { mark: TPerson["mark"]; words: TData["marks"] }) {
  return mark ? <MarkBadge mark={mark} words={words} /> : <span className={small}>No mark</span>;
}

/** One company goal: where it stands, then each person with the goals they hold under it. */
function GoalDetail({ goal, data, workspaceSlug }: { goal: TGoal; data: TData; workspaceSlug: string }) {
  return (
    <>
      <div className="flex items-center justify-between gap-2">
        <span className="flex items-center gap-2">
          <StateBadge state={goal.state} words={data.states} />
          <span className="text-body-sm-regular text-secondary">{summary(goal)}</span>
        </span>
        <Link
          href={`/${workspaceSlug}/teamos/kpis/?part=goals&goal=${goal.id}`}
          className="text-body-sm-regular text-accent-primary hover:underline"
        >
          Open the goal
        </Link>
      </div>
      <MarkBar goal={goal} words={data.marks} />
      {goal.people.map((person) => (
        <div key={person.id} className="flex flex-col gap-1 rounded-md border border-subtle p-3">
          <div className="flex items-center justify-between gap-2">
            <PersonLink person={person} workspaceSlug={workspaceSlug} />
            <Mark mark={person.mark} words={data.marks} />
          </div>
          {person.goals.map((row) => (
            <div key={row.name} className="flex items-center justify-between gap-2">
              <p className="text-body-xs-regular text-secondary">{row.name}</p>
              <span className={small}>{row.mark ? data.marks[row.mark] : (row.figure ?? "No mark")}</span>
            </div>
          ))}
        </div>
      ))}
    </>
  );
}

/** People with their marks over all their goals. */
function PeopleList({ people, data, workspaceSlug }: { people: TPerson[]; data: TData; workspaceSlug: string }) {
  if (people.length === 0) return <p className="text-body-sm-regular text-tertiary">Nobody.</p>;
  return (
    <>
      {people.map((person) => (
        <div key={person.id} className="flex items-center justify-between gap-2">
          <PersonLink person={person} workspaceSlug={workspaceSlug} />
          <Mark mark={person.mark} words={data.marks} />
        </div>
      ))}
    </>
  );
}

function GoalRow({ goal, data, onOpen }: { goal: TGoal; data: TData; onOpen: () => void }) {
  return (
    <button
      type="button"
      aria-label={`${goal.name}: ${[data.states[goal.state], summary(goal)].filter(Boolean).join(", ")}. See who`}
      className="grid w-full grid-cols-[minmax(0,1fr)_minmax(0,1.2fr)_4.5rem_6.5rem] items-center gap-4 rounded-md px-2 py-1.5 text-left hover:bg-layer-1"
      onClick={onOpen}
    >
      <span className="truncate text-body-sm-regular text-primary">{goal.name}</span>
      <MarkBar goal={goal} words={data.marks} />
      <span className={`${small} text-right tabular-nums`}>{summary(goal)}</span>
      <StateBadge state={goal.state} words={data.states} />
    </button>
  );
}

export function GoalProgressView({ data, workspaceSlug }: { data: TData; workspaceSlug: string }) {
  const [open, setOpen] = useState<TOpen>(null);
  if (data.goals.length === 0) return null;
  const onTrack = data.goals.filter((g) => g.state === "on_track");
  const meeting = data.people.filter(metUp);
  const unmarked = data.people.filter((p) => p.mark == null);
  const goal = open && "goal" in open ? data.goals.find((g) => g.id === open.goal) : undefined;
  const list = open && "list" in open ? open.list : null;
  const close = () => setOpen(null);
  const tiles = [
    { list: "goals" as const, label: "On track", value: `${onTrack.length} of ${data.goals.length}` },
    {
      list: "meeting" as const,
      label: "People meeting goals",
      value: `${meeting.length} of ${data.people.length}`,
    },
    { list: "unmarked" as const, label: "No mark yet", value: String(unmarked.length) },
  ];
  return (
    <div className="flex min-h-0 flex-1 flex-col gap-2 overflow-auto">
      <div className="flex flex-wrap gap-6">
        {tiles.map((t) => (
          <button
            key={t.list}
            type="button"
            className={tile}
            aria-label={`${t.label}: ${t.value}. See which`}
            onClick={() => setOpen({ list: t.list })}
          >
            <span className="text-body-xs-regular text-tertiary">{t.label}</span>
            <span className="text-body-md-semibold text-primary tabular-nums">{t.value}</span>
          </button>
        ))}
      </div>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <Legend words={data.marks} />
        <p className={small}>{data.quarter}</p>
      </div>
      <div>
        {data.goals.map((g) => (
          <GoalRow key={g.id} goal={g} data={data} onOpen={() => setOpen({ goal: g.id })} />
        ))}
      </div>
      {data.hidden_people > 0 && <p className={small}>{plural(data.hidden_people, "person", "people")} not shown.</p>}
      {goal && (
        <Detail title={goal.name} onClose={close}>
          <GoalDetail goal={goal} data={data} workspaceSlug={workspaceSlug} />
        </Detail>
      )}
      {list === "goals" && (
        <Detail title="Company goals" onClose={close}>
          {data.goals.map((g) => (
            <GoalRow key={g.id} goal={g} data={data} onOpen={() => setOpen({ goal: g.id })} />
          ))}
        </Detail>
      )}
      {list === "meeting" && (
        <Detail title="People" onClose={close}>
          <PeopleList people={data.people.filter((p) => p.mark != null)} data={data} workspaceSlug={workspaceSlug} />
        </Detail>
      )}
      {list === "unmarked" && (
        <Detail title="No mark yet" onClose={close}>
          <PeopleList people={unmarked} data={data} workspaceSlug={workspaceSlug} />
        </Detail>
      )}
    </div>
  );
}
