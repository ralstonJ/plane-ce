/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { useRouter } from "next/navigation";
import { mutate } from "swr";
import { setToast } from "@plane/blocks/toast";
import { DashboardDialog } from "@/teamos/components/dashboards/common";
import { plural } from "@/teamos/components/format";
import { dashboardsService } from "@/teamos/services/dashboards.service";
import type { TTeamosDashboards } from "@/teamos/types";

/** "New dashboard": empty, from a template or as a copy of one the person sees. It opens the one it made. */
export function NewDashboardDialog({
  slug,
  open,
  list,
  onClose,
}: {
  slug: string;
  open: boolean;
  list: TTeamosDashboards;
  onClose: () => void;
}) {
  const router = useRouter();
  return (
    <DashboardDialog
      open={open}
      dashboard={null}
      choices={list}
      starts={[
        { id: "empty", label: "Nothing: an empty dashboard" },
        ...list.templates.map((t) => ({
          id: `template:${t.id}`,
          label: `The template "${t.name}"`,
          name: t.name,
          description: `${t.description} (${plural(t.widget_count, "widget")}, which you then change as you like.)`,
        })),
        ...list.dashboards.map((d) => ({
          id: `copy:${d.id}`,
          label: `A copy of "${d.name}"`,
          name: `Copy of ${d.name}`,
          project: d.project?.id,
          description: `A copy of each of its ${plural(d.widget_count, "widget")}. "${d.name}" stays as it is.`,
        })),
      ]}
      onClose={onClose}
      save={async (input) => {
        const answer = await dashboardsService.add(slug, input);
        setToast({ type: "success", title: `Made the dashboard "${answer.dashboard.name}"` });
        await mutate(`TEAMOS_DASHBOARDS_${slug}`);
        router.push(`/${slug}/teamos/dashboards/${answer.dashboard.id}/`);
      }}
    />
  );
}
