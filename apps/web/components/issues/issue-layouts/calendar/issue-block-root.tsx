/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import React, { useEffect, useRef, useState } from "react";
import { combine } from "@atlaskit/pragmatic-drag-and-drop/combine";
import { draggable } from "@atlaskit/pragmatic-drag-and-drop/element/adapter";
import { observer } from "mobx-react";
// plane helpers
import { useOutsideClickDetector } from "@plane/hooks";
// components
import { useIssueDetail } from "@/hooks/store/use-issue-detail";
import { teamosDayOf } from "@/teamos/components/work-items/calendar-day"; // TEAMOS: any date
import { useTeamosCalendarDate } from "@/teamos/components/work-items/calendar-dates"; // TEAMOS: any date
import type { TRenderQuickActions } from "../list/list-view-types";
import { HIGHLIGHT_CLASS } from "../utils";
import { CalendarIssueBlock } from "./issue-block";
// types

type Props = {
  issueId: string;
  quickActions: TRenderQuickActions;
  isDragDisabled: boolean;
  isEpic?: boolean;
  canEditProperties: (projectId: string | undefined) => boolean;
};

export const CalendarIssueBlockRoot = observer(function CalendarIssueBlockRoot(props: Props) {
  const { issueId, quickActions, isDragDisabled, isEpic = false, canEditProperties } = props;

  const issueRef = useRef<HTMLAnchorElement | null>(null);
  const [isDragging, setIsDragging] = useState(false);

  const {
    issue: { getIssueById },
  } = useIssueDetail();

  const issue = getIssueById(issueId);

  // TEAMOS: begin (when it was created, updated or completed is not changed by moving it)
  // const canDrag = !isDragDisabled && canEditProperties(issue?.project_id ?? undefined);
  const { name: teamosDate, canMove } = useTeamosCalendarDate();
  const canDrag = canMove && !isDragDisabled && canEditProperties(issue?.project_id ?? undefined);
  // TEAMOS: end

  useEffect(() => {
    const element = issueRef.current;

    if (!element) return;

    return combine(
      draggable({
        element,
        canDrag: () => canDrag,
        // TEAMOS: begin (the day of the date the calendar shows)
        // getInitialData: () => ({ id: issue?.id, date: issue?.target_date }),
        getInitialData: () => ({ id: issue?.id, date: teamosDayOf(issue, teamosDate) }),
        // TEAMOS: end
        onDragStart: () => {
          setIsDragging(true);
        },
        onDrop: () => {
          setIsDragging(false);
        },
      })
    );
    // TEAMOS: begin (the date the calendar shows)
    // }, [issue, canDrag]);
  }, [issue, canDrag, teamosDate]);
  // TEAMOS: end

  useOutsideClickDetector(issueRef, () => {
    issueRef?.current?.classList?.remove(HIGHLIGHT_CLASS);
  });

  if (!issue) return null;

  return (
    <CalendarIssueBlock
      isDragging={isDragging}
      issue={issue}
      quickActions={quickActions}
      ref={issueRef}
      isEpic={isEpic}
    />
  );
});
