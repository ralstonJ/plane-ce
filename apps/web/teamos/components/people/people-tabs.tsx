/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import type { ReactNode } from "react";
import Link from "next/link";

const TABS = [
  { key: "people", label: "People", path: "people" },
  { key: "chart", label: "My chart", path: "chart" },
] as const;

/**
 * The top of the People page: its heading and its two tabs, the list of everyone ("People") and the org chart
 * from where the reader is ("My chart"). Each tab is a page with its own address (/teamos/people/ and
 * /teamos/chart/), so a link to either still opens it; the top bar's menu has one item, "People", for both.
 */
export function PeopleTabs({
  slug,
  current,
  action,
}: {
  slug: string;
  current: (typeof TABS)[number]["key"];
  /** A button beside the heading, such as "Add a person". */
  action?: ReactNode;
}) {
  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <h1 className="text-h4-semibold text-primary">People</h1>
        {action}
      </div>
      <nav aria-label="People" className="flex gap-1 border-b border-subtle">
        {TABS.map((tab) => (
          <Link
            key={tab.key}
            href={`/${slug}/teamos/${tab.path}/`}
            aria-current={tab.key === current ? "page" : undefined}
            className={`shrink-0 border-b-2 px-3 py-2 text-body-sm-medium whitespace-nowrap ${
              tab.key === current
                ? "border-accent-strong text-accent-primary"
                : "border-transparent text-secondary hover:text-primary"
            }`}
          >
            {tab.label}
          </Link>
        ))}
      </nav>
    </div>
  );
}
