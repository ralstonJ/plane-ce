/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import useSWR, { useSWRConfig } from "swr";
import { FlagOutline } from "@makeplane/propel/icons";
import { setToast } from "@plane/blocks/toast";
import { SidebarPropertyListItem } from "@/components/common/layout/sidebar/property-list-item";
import { toTeamosError } from "@/teamos/services/api.service";
import { fieldControl } from "@/teamos/components/work-items/field-value";
import { cellKey } from "@/teamos/components/work-items/table-columns";
import { goalsKey, kpisService } from "@/teamos/services/kpis.service";

/**
 * "Company goal", the first of every work item's fields: the company goal the work item is linked to (goals.py),
 * which whoever may change the work item picks from the company's open goals (the KPIs page keeps them), or
 * takes off with "None". It is there on every work item, with "None" alone while the company has no open goal.
 */
export function TeamosWorkItemGoal({
  workspaceSlug,
  projectId,
  issueId,
  disabled,
}: {
  workspaceSlug: string;
  projectId: string;
  issueId: string;
  disabled: boolean;
}) {
  const key = workspaceSlug && projectId && issueId ? `TEAMOS_GOAL_OF_${workspaceSlug}_${projectId}_${issueId}` : null;
  const { data, mutate } = useSWR(key, () => kpisService.workItemGoal(workspaceSlug, projectId, issueId));
  const { mutate: refresh } = useSWRConfig();
  if (!data) return null;

  const save = async (goalId: string) => {
    try {
      const answer = await kpisService.setWorkItemGoal(workspaceSlug, projectId, issueId, goalId || null);
      await mutate(answer, { revalidate: false });
      void refresh(goalsKey(workspaceSlug));
      void refresh(cellKey(workspaceSlug, projectId, issueId)); // its row in the table
    } catch (failure) {
      setToast({ type: "error", title: "Goal not saved", message: toTeamosError(failure).message });
      await mutate();
    }
  };
  // The goal it has stays in the list when it is no longer open (achieved or missed).
  const options =
    data.goal && !data.goals.some((g) => g.id === data.goal?.id) ? [data.goal, ...data.goals] : data.goals;

  return (
    <SidebarPropertyListItem icon={FlagOutline} label="Company goal">
      <select
        aria-label="Company goal"
        className={fieldControl}
        disabled={disabled || !data.can_edit}
        value={data.goal?.id ?? ""}
        onChange={(event) => void save(event.target.value)}
      >
        <option value="">None</option>
        {options.map((goal) => (
          <option key={goal.id} value={goal.id}>
            {goal.name}
          </option>
        ))}
      </select>
    </SidebarPropertyListItem>
  );
}
