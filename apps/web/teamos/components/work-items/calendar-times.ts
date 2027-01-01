/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { sortBy } from "lodash-es";

/** The hours of a week on the calendar, as numbers: minutes from midnight, and which cards share a time. */

export const LAST = 23 * 60 + 45; // the latest quarter of an hour a card is dropped on
const STEP = 15;
const LENGTH = 60; // a card stands for an hour: a work item's date has a beginning and no end

/** "2026-12-14T09:30" or "09:30" as minutes from midnight. */
export const minutesOf = (time: string): number => {
  const [hours, minutes] = time.slice(-5).split(":");
  return Number(hours) * 60 + Number(minutes);
};

export const timeText = (minutes: number): string =>
  `${String(Math.floor(minutes / 60)).padStart(2, "0")}:${String(minutes % 60).padStart(2, "0")}`;

/** The quarter of an hour nearest to that many minutes, within the day. */
export const quarterOf = (minutes: number): number => Math.min(LAST, Math.max(0, Math.round(minutes / STEP) * STEP));

export type TTimed = { id: string; minutes: number };
/** At one time: a card, or the cards there was no room for; in the left half of the day, the right, or all of it. */
export type TPlaced = { items: TTimed[]; minutes: number; half: 0 | 1 | undefined };

/**
 * The cards of one day, two beside each other at most. Of three or more within one hour the first keeps the left
 * half, and the rest are together on the right.
 */
export function placed(timed: TTimed[]): TPlaced[] {
  const cards: TPlaced[] = [];
  let group: TPlaced[] = []; // those that touch each other, in a chain
  const ends = [0, 0]; // when each half is free again
  let right: TPlaced | undefined; // the last card on the right, which takes those there is no room for
  const inOrder = sortBy(timed, ["minutes", "id"]);
  for (const item of inOrder) {
    if (item.minutes >= Math.max(...ends)) {
      if (group.length === 1) group[0].half = undefined;
      group = [];
    }
    const half = item.minutes >= ends[0] ? 0 : 1;
    if (half === 1 && right && item.minutes < ends[1]) {
      right.items.push(item);
      continue;
    }
    const card: TPlaced = { items: [item], minutes: item.minutes, half };
    ends[half] = item.minutes + LENGTH;
    group.push(card);
    if (half === 1) right = card;
    cards.push(card);
  }
  if (group.length === 1) group[0].half = undefined;
  return cards;
}
