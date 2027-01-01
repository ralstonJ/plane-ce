/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { observer } from "mobx-react";
import Link from "next/link";
import { Icon } from "@makeplane/propel/components/icon";
import { Menu, MenuContent, MenuItem, MenuTrigger } from "@makeplane/propel/components/menu";
import { Tooltip } from "@makeplane/propel/components/tooltip";
import { IconButton } from "@makeplane/propel/elements/icon-button";
import { TEAMOS_MENU_ITEMS, useTeamosPages } from "./sidebar-items";

const LABEL = "Company pages";
const DOTS = [3, 9, 15];

/** Nine dots, three by three: the icon set has none. */
function NineDots({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 18 18" fill="currentColor" aria-hidden="true" className={className}>
      {DOTS.flatMap((y) => DOTS.map((x) => <circle key={`${x}-${y}`} cx={x} cy={y} r={1.6} />))}
    </svg>
  );
}

/**
 * The company's pages (KPIs, People and Org structure) behind a nine-dot button on Plane's top bar, built as the
 * Help menu beside it is: each page a link, the one the person is on marked as current, and the button drawn
 * as selected while they are on any of them. Each person sees the pages their role in the workspace allows, as
 * in the sidebar (useTeamosPages). One marked line in Plane's components/navigation/top-navigation-root.tsx
 * renders it.
 */
export const TeamosPagesMenu = observer(function TeamosPagesMenu() {
  const { slug, pages } = useTeamosPages(TEAMOS_MENU_ITEMS);
  if (!slug || pages.length === 0) return null;
  const here = pages.some((page) => page.current);
  return (
    <Menu>
      <Tooltip label={LABEL} side="bottom">
        <MenuTrigger
          render={
            <IconButton
              variant="ghost"
              size="md"
              aria-label={LABEL}
              render={
                <button
                  type="button"
                  className={`data-popup-open:bg-layer-transparent-active ${
                    here ? "bg-layer-transparent-selected !text-icon-primary" : ""
                  }`}
                />
              }
            >
              <NineDots className="size-4.5" />
            </IconButton>
          }
        />
      </Tooltip>
      <MenuContent side="bottom" align="end">
        {pages.map(({ item, href, current }) => (
          <MenuItem
            key={item.key}
            icon={<Icon icon={item.icon} tint="secondary" />}
            label={item.label}
            render={<Link href={href} aria-current={current ? "page" : undefined} />}
          />
        ))}
      </MenuContent>
    </Menu>
  );
});
