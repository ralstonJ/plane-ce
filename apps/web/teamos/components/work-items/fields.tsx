/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

/**
 * "Fields" in a work item's properties (Plane's sidebar, on the work item's page and in its peek view): the
 * fields of the template it was made from, with their values, which whoever may edit the work item changes in
 * place. A marked line in components/issues/issue-detail/sidebar-sections.tsx renders it; a work item made
 * without a template has only the first of them: the company goal it is linked to (goal.tsx), which every work item has.
 */

import useSWR, { useSWRConfig } from "swr";
import {
  CalendarOutline,
  DropdownOutline,
  HashOutline,
  TextOutline,
  ToggleOnOutline,
  UserOutline,
} from "@makeplane/propel/icons";
import { setToast } from "@plane/blocks/toast";
import { SidebarPropertyListItem } from "@/components/common/layout/sidebar/property-list-item";
import { IssueDetailSidebarGroup } from "@/components/issues/issue-detail/sidebar-group";
import { toTeamosError } from "@/teamos/services/api.service";
import { TeamosWorkItemsService } from "@/teamos/services/work-items.service";
import type { TTeamosWorkItemField } from "@/teamos/types";
import { TeamosFieldValue as FieldValue } from "@/teamos/components/work-items/field-value";
import { tellCalendar } from "@/teamos/components/work-items/calendar-day";
import { TeamosWorkItemGoal } from "@/teamos/components/work-items/goal";
import { cellKey } from "@/teamos/components/work-items/table-columns";

const service = new TeamosWorkItemsService();
const ICONS = {
  text: TextOutline,
  number: HashOutline,
  date: CalendarOutline,
  datetime: CalendarOutline,
  choice: DropdownOutline,
  person: UserOutline,
  checkbox: ToggleOnOutline,
};

export function TeamosWorkItemFields({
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
  const key = workspaceSlug && projectId && issueId ? `TEAMOS_FIELDS_${workspaceSlug}_${projectId}_${issueId}` : null;
  const { data, mutate } = useSWR(key, () => service.fields(workspaceSlug, projectId, issueId));
  const { mutate: refresh } = useSWRConfig();
  const goal = <TeamosWorkItemGoal {...{ workspaceSlug, projectId, issueId, disabled }} />;

  const save = async (field: TTeamosWorkItemField, value: string | boolean | null) => {
    try {
      const fields = await service.change(workspaceSlug, projectId, issueId, { [field.key]: value });
      await mutate(fields, { revalidate: false });
      void refresh(cellKey(workspaceSlug, projectId, issueId)); // its row in the table
      tellCalendar(issueId, fields); // its card, when the calendar is behind this peek
    } catch (failure) {
      setToast({ type: "error", title: `${field.label} not saved`, message: toTeamosError(failure).message });
      await mutate();
    }
  };

  return (
    <>
      <div className="w-full border-t border-subtle" />
      <IssueDetailSidebarGroup label="Fields">
        {goal}
        {(data ?? []).map((field) => (
          <SidebarPropertyListItem key={field.field_id} icon={ICONS[field.type]} label={field.label}>
            <FieldValue field={field} disabled={disabled} save={(value) => save(field, value)} />
          </SidebarPropertyListItem>
        ))}
      </IssueDetailSidebarGroup>
    </>
  );
}
