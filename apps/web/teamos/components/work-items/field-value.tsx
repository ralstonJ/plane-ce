/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

/**
 * One template field's value, changed in place: in a work item's properties (fields.tsx) and in its cell of the
 * project's table (table-columns.tsx). A choice is a select, a checkbox a tick, a person is read, and the rest
 * are typed and saved on Enter or on leaving the box.
 */

import { useState } from "react";
import type { TTeamosWorkItemField } from "@/teamos/types";
import { inputType } from "@/teamos/components/field-input";

/** How a field's control looks: the template fields and the company goal (goal.tsx). */
export const fieldControl =
  "h-8 w-full rounded-md border border-transparent bg-transparent px-2 text-body-xs-regular text-primary hover:border-subtle focus:border-accent-strong focus:outline-none disabled:cursor-not-allowed";
const control = fieldControl;

export function TeamosFieldValue({
  field,
  disabled,
  save,
}: {
  field: TTeamosWorkItemField;
  disabled: boolean;
  save: (value: string | boolean | null) => Promise<void>;
}) {
  const [draft, setDraft] = useState<string | null>(null);
  const shown = draft ?? (typeof field.value === "string" ? field.value : "");
  const commit = async () => {
    if (draft === null) return;
    if (draft !== (field.value ?? "")) await save(draft);
    setDraft(null);
  };

  if (field.type === "choice")
    return (
      <select
        aria-label={field.label}
        className={control}
        disabled={disabled}
        value={typeof field.value === "string" ? field.value : ""}
        onChange={(event) => void save(event.target.value || null)}
      >
        <option value="">—</option>
        {field.options.map((option) => (
          <option key={option.id} value={option.id}>
            {option.label}
          </option>
        ))}
      </select>
    );
  if (field.type === "checkbox")
    return (
      <input
        type="checkbox"
        aria-label={field.label}
        disabled={disabled}
        checked={field.value === true}
        onChange={(event) => void save(event.target.checked)}
      />
    );
  if (field.type === "person")
    return <span className="px-2 text-body-xs-regular text-primary">{field.text || "—"}</span>;
  return (
    <input
      aria-label={field.label}
      className={control}
      disabled={disabled}
      type={inputType(field.type)}
      placeholder="—"
      value={shown}
      onChange={(event) => setDraft(event.target.value)}
      onBlur={() => void commit()}
      onKeyDown={(event) => {
        if (event.key === "Enter") event.currentTarget.blur();
        if (event.key === "Escape") setDraft(null);
      }}
    />
  );
}
