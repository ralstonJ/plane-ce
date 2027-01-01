# 0044. The company's pages are in a menu on the top bar

- Status: Accepted
- Date: 2026-12-29

## Context

Every TeamOS page was an item of Plane's sidebar: Notifications, Dashboards, KPIs, People, Org structure and Admin, between Plane's own items and the projects. The sidebar is where a person's daily work is (their projects, notifications and dashboards); KPIs, People and Org structure are about the company, opened now and then, and they took half of the list.

## Decision

- KPIs, People and Org structure leave the sidebar. They are in one menu behind a nine-dot button, "Company pages", on Plane's top bar, before the user menu.
- Notifications, Dashboards and Admin stay in the sidebar.
- The menu follows the same rules as the sidebar: each person sees the pages their role in the workspace allows (a guest has no KPIs), and the pages keep their addresses.
- The button is drawn as selected while the person is on one of its pages, since the sidebar no longer shows where they are.

## Consequences

- Plane's top bar (`components/navigation/top-navigation-root.tsx`) has two marked lines, which a Plane release that changes the top bar can conflict with.
- A new company page goes in `TEAMOS_MENU_ITEMS`; a page for daily work in `TEAMOS_SIDEBAR_ITEMS`.
- The pages are one click further away: the button, then the page.
