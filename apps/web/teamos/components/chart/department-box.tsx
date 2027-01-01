/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

/** The outline and fill of a department's own box, on My chart and on Structure's role chart. */
export const DEPARTMENT_BOX_CLASS = "border-transparent bg-accent-subtle";

/** A department's own box: just its name, over the people or roles of it where it starts; its whole path on hover. */
export function DepartmentBox({ department }: { department: { name: string; path: string[] } }) {
  return (
    <div
      className="flex size-full flex-col items-center justify-center gap-0.5 px-3 text-center"
      title={department.path.join(" › ")}
    >
      <span className="max-w-full truncate text-body-md-medium text-primary">{department.name}</span>
    </div>
  );
}
