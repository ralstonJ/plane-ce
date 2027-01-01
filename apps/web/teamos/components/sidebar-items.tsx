/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { observer } from "mobx-react";
import Link from "next/link";
import { useParams, usePathname } from "next/navigation";
import useSWR from "swr";
import { ListItem, ListItemLabel } from "@makeplane/propel/components/list";
import { ListItemLink } from "@makeplane/propel/elements/list";
import {
  AnalyticsOutline,
  AutoReminderOutline,
  DashboardsOutline,
  HierarchyOutline,
  MembersOutline,
  ShieldOutline,
} from "@makeplane/propel/icons";
import { EUserPermissionsLevel } from "@plane/constants";
import { EUserWorkspaceRoles } from "@plane/types";
import { joinUrlPath } from "@plane/utils";
import { useAppTheme } from "@/hooks/store/use-app-theme";
import { useUserPermissions } from "@/hooks/store/user";
import { useTeamosAccess } from "@/teamos/hooks/use-teamos";
import { notificationsService, unreadKey } from "@/teamos/services/notifications.service";
import type { TTeamosPermission } from "@/teamos/types";

export type TeamosPage = {
  key: string;
  label: string;
  /** The page's address inside the workspace, as Plane writes its own: "/teamos/people/". */
  href: string;
  /** Plane's workspace roles that see the item. The page itself checks again what each person may do. */
  access: EUserWorkspaceRoles[];
  icon: typeof AnalyticsOutline;
  /** Whether the item is the current page: this page alone, or this page and the pages under it. */
  exact: boolean;
  /** Other pages the item is current on: the tabs of its page that have an address of their own. */
  also?: string[];
  /** A TeamOS permission the person needs too (an admin of the workspace has every one). */
  permission?: TTeamosPermission;
  /** Drawn right under Plane's Home, before Plane's other items, and not with the rest. */
  underHome?: boolean;
};

/** Whether Plane's own "Stickies" item shows in the sidebar: TeamOS leaves it out (and out of "Customize navigation"). */
export const TEAMOS_SHOWS_STICKIES = false;

/** Whether Plane's own "Workspace" section (Projects, Views, Analytics, Archives, More) shows in the sidebar:
 * TeamOS leaves it out. The projects are listed under it as before, and the pages keep their addresses. */
export const TEAMOS_SHOWS_WORKSPACE_MENU = false;

const EVERYONE = [EUserWorkspaceRoles.ADMIN, EUserWorkspaceRoles.MEMBER, EUserWorkspaceRoles.GUEST];

/** The TeamOS pages in Plane's sidebar, in this order, after Plane's own; one marked underHome sits right under
 * Home instead. A feature adds its page here, or to the menu below. */
export const TEAMOS_SIDEBAR_ITEMS: TeamosPage[] = [
  {
    key: "teamos-notifications",
    label: "Notifications",
    href: "/teamos/notifications/",
    access: EVERYONE,
    icon: AutoReminderOutline,
    exact: false,
  },
  {
    key: "teamos-dashboards",
    label: "Dashboards",
    href: "/teamos/dashboards/",
    access: EVERYONE,
    icon: DashboardsOutline,
    exact: false,
    underHome: true,
  },
  {
    key: "teamos-admin",
    label: "Admin",
    href: "/teamos/admin/",
    access: [EUserWorkspaceRoles.ADMIN, EUserWorkspaceRoles.MEMBER],
    icon: ShieldOutline,
    exact: false,
    permission: "can_edit_chart",
  },
];

/** The company's pages, in this order, in the nine-dot menu of Plane's top bar (pages-menu.tsx). They are not
 * in the sidebar. */
export const TEAMOS_MENU_ITEMS: TeamosPage[] = [
  {
    key: "teamos-kpis",
    label: "KPIs",
    href: "/teamos/kpis/",
    access: [EUserWorkspaceRoles.ADMIN, EUserWorkspaceRoles.MEMBER],
    icon: AnalyticsOutline,
    exact: false,
  },
  {
    key: "teamos-people",
    label: "People",
    href: "/teamos/people/",
    access: EVERYONE,
    icon: MembersOutline,
    exact: false,
    // "My chart" is a tab of People, with an address of its own.
    also: ["/teamos/chart/"],
  },
  {
    key: "teamos-structure",
    label: "Org structure",
    href: "/teamos/structure/",
    access: EVERYONE,
    icon: HierarchyOutline,
    exact: false,
  },
];

const trimmed = (path: string) => path.replace(/\/+$/, "");

export function isCurrent(item: TeamosPage, pathname: string, href: string): boolean {
  const here = trimmed(pathname);
  const page = trimmed(href);
  return item.exact ? here === page : here === page || here.startsWith(`${page}/`);
}

/** Those of a list of pages the person sees, each with its address in this workspace and whether it is the page
 * they are on. The sidebar and the top bar's menu both read their pages here. */
export function useTeamosPages(items: TeamosPage[]) {
  const pathname = usePathname();
  const { workspaceSlug } = useParams();
  const { allowPermissions } = useUserPermissions();
  const slug = workspaceSlug?.toString() || "";
  const { can, fetchAccess } = useTeamosAccess();
  useSWR(slug ? `TEAMOS_ACCESS_${slug}` : null, () => fetchAccess(slug), {
    revalidateIfStale: false,
    revalidateOnFocus: false,
    shouldRetryOnError: false,
  });
  const pages = items
    .filter(
      (item) =>
        allowPermissions(item.access, EUserPermissionsLevel.WORKSPACE, slug) &&
        (!item.permission || can(slug, item.permission))
    )
    .map((item) => ({
      item,
      href: joinUrlPath(slug, item.href),
      current: [item.href, ...(item.also ?? [])].some((path) => isCurrent(item, pathname, joinUrlPath(slug, path))),
    }));
  return { slug, pages };
}

/**
 * The TeamOS items of Plane's sidebar menu, drawn with the same list components and the same click
 * behaviour as Plane's own items (SidebarItemBase), so the menu reads as one. Plane's
 * components/workspace/sidebar/sidebar-menu-items.tsx renders it twice, in marked lines: the items that go under
 * Home (underHome), and the rest after Plane's own.
 */
export const TeamosSidebarItems = observer(function TeamosSidebarItems({ underHome = false }: { underHome?: boolean }) {
  const { toggleSidebar, isExtendedSidebarOpened, toggleExtendedSidebar } = useAppTheme();
  const { slug, pages: all } = useTeamosPages(TEAMOS_SIDEBAR_ITEMS);
  const pages = all.filter(({ item }) => !!item.underHome === underHome);
  // The unread count beside "Notifications", read again each minute and whenever the window comes back.
  const { data: unread } = useSWR(
    slug ? unreadKey(slug) : null,
    () => notificationsService.inbox(slug, { unread: true, limit: 1 }).then((answer) => answer.unread),
    { refreshInterval: 60_000, shouldRetryOnError: false }
  );

  const handleLinkClick = () => {
    if (window.innerWidth < 768) toggleSidebar();
    if (isExtendedSidebarOpened) toggleExtendedSidebar(false);
  };

  return (
    <>
      {pages.map(({ item, href, current }) => (
        <ListItem key={item.key} density="comfortable">
          <ListItemLink
            href={href}
            render={<Link href={href} />}
            onClick={handleLinkClick}
            aria-current={current ? "page" : undefined}
          >
            <item.icon className="size-4 flex-shrink-0" />
            <ListItemLabel>{item.label}</ListItemLabel>
            {item.key === "teamos-notifications" && !!unread && (
              <span
                aria-label={`${unread} unread`}
                className="ml-auto rounded-full bg-accent-primary px-1.5 text-body-xs-medium text-on-color"
              >
                {unread > 99 ? "99+" : unread}
              </span>
            )}
          </ListItemLink>
        </ListItem>
      ))}
    </>
  );
});
