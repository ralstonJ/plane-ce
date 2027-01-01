/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

/**
 * What a hook does, said plainly on its page: what happens when something is sent, which part of what is sent goes
 * where, and an example to copy, a web form or a request with JSON, written from the hook's own mapping. The secret
 * is never in it: YOUR_SECRET stands in its place, since the page does not have it.
 */

import { useState } from "react";
import { Button } from "@makeplane/propel/components/button";
import { SelectField } from "@makeplane/propel/components/select-field";
import type { TTeamosHook, TTeamosHooks } from "@/teamos/types";
import { copy } from "./hooks";

const SECRET = "YOUR_SECRET";
const PLACEHOLDER = /\{([^{}]*)\}/g;

type TPart = { label: string; pattern: string; kind: string };

/** Each part of the work item the hook fills, by its name on the page, with where it comes from. */
export function partsOf(data: TTeamosHooks, hook: TTeamosHook): TPart[] {
  const { fields, ...parts } = hook.mapping;
  const templateId = hook.template?.id ?? data.templates.find((t) => t.is_default)?.id;
  const known = new Map((data.templates.find((t) => t.id === templateId)?.fields ?? []).map((f) => [f.key, f]));
  return [
    ...data.targets.flatMap((t) => {
      const pattern = parts[t.key];
      return pattern ? [{ label: t.label, pattern, kind: t.key as string }] : [];
    }),
    ...Object.entries(fields ?? {}).map(([key, pattern]) => ({
      label: known.get(key)?.label ?? key,
      pattern,
      kind: known.get(key)?.type ?? "text",
    })),
  ];
}

/** What the hook does, in a sentence. */
export function whatItDoes(data: TTeamosHooks, hook: TTeamosHook): string {
  const project = data.project.name;
  const start =
    "every_minutes" in hook.pull && hook.pull.enabled
      ? `Every ${hook.pull.every_minutes} minutes this hook checks its source. For each record it finds,`
      : "When something is sent to this hook,";
  if (hook.mode === "update") return `${start} the matching work item in ${project} is updated. It never creates one.`;
  if (hook.mode === "upsert" && hook.mapping.external_id)
    return `${start} a work item is created in ${project}, or updated if the same id came before.`;
  return `${start} a new work item is created in ${project}.`;
}

const pathsIn = (pattern: string) => [...pattern.matchAll(PLACEHOLDER)].map((match) => match[1]!.trim());

/** Where a part comes from, in words when it is one thing only. */
function sourceWords(pattern: string) {
  if (pattern === "{$now}") return "The time it arrives";
  if (pattern === "{$today}") return "The day it arrives";
  const whole = /^\{([^{}]*)\}$/.exec(pattern);
  if (whole) return <code>{whole[1]}</code>;
  return pathsIn(pattern).length ? <code>{pattern}</code> : `Always "${pattern}"`;
}

export function WhatGoesWhere({ data, hook }: { data: TTeamosHooks; hook: TTeamosHook }) {
  const parts = partsOf(data, hook);
  if (!parts.length) return <p className="text-body-sm-regular text-tertiary">Nothing is filled in yet: use Edit.</p>;
  return (
    <table className="w-full max-w-xl text-left text-body-sm-regular">
      <thead>
        <tr className="border-b border-subtle text-tertiary">
          <th className="font-normal py-1.5 pr-4">What is sent</th>
          <th className="font-normal py-1.5">Where it goes in the work item</th>
        </tr>
      </thead>
      <tbody>
        {parts.map((part) => (
          <tr key={`${part.kind} ${part.label}`} className="border-b border-subtle text-primary">
            <td className="py-1.5 pr-4 break-words">{sourceWords(part.pattern)}</td>
            <td className="py-1.5">{part.label}</td>
          </tr>
        ))}
        {takesForms(hook, parts) && (
          <tr className="border-b border-subtle text-primary">
            <td className="py-1.5 pr-4">Files, from a web form</td>
            <td className="py-1.5">Attachments</td>
          </tr>
        )}
      </tbody>
    </table>
  );
}

// ---- the example -----------------------------------------------------------------------------------------------
const SAMPLES: Record<string, string> = {
  assignees: "ana@example.com",
  priority: "high",
  state: "Done",
  external_id: "A-101",
  start_date: "2026-01-15",
  target_date: "2026-01-31",
  created_at: "2026-01-15T09:00:00Z",
  completed_at: "2026-01-30T17:00:00Z",
  date: "2026-01-15",
  datetime: "2026-01-15T09:00:00Z",
  number: "10",
};
const INPUT_TYPES: Record<string, string> = {
  assignees: "email",
  start_date: "date",
  target_date: "date",
  created_at: "datetime-local",
  completed_at: "datetime-local",
  date: "date",
  datetime: "datetime-local",
  number: "number",
};

/**
 * What the sender sends, by its path, each once, called by its own name ("alert.title" is "title"): the mapping's own
 * values ({$now}) and a form's files are not. It takes the kind of the part it fills when it fills that part alone.
 */
function sentOf(parts: TPart[]) {
  const sent = new Map<string, { label: string; kind: string }>();
  for (const { pattern, kind } of parts)
    for (const path of pathsIn(pattern)) {
      if (path.startsWith("$") || /^files(\.|$)/.test(path)) continue;
      const alone = pattern === `{${path}}`;
      if (sent.has(path) && !alone) continue;
      const names = path.split(".").filter((step) => !/^-?\d+$/.test(step));
      const label = (names.at(-1) ?? path).replaceAll("_", " ");
      sent.set(path, { label, kind: /e-?mail/i.test(path) ? "assignees" : alone ? kind : "text" });
    }
  return [...sent];
}

type TNode = { value?: string; children: Map<string, TNode> };

/** A tree of the paths as JSON: {alert: {title}} for alert.title, a list where the steps are numbers. */
function plain(node: TNode): unknown {
  if (!node.children.size) return node.value ?? "";
  const entries = [...node.children].map(([key, child]) => [key, plain(child)] as const);
  return entries.every(([key]) => /^-?\d+$/.test(key))
    ? entries.map(([, value]) => value)
    : Object.fromEntries(entries);
}

function nested(entries: [string, string][]): unknown {
  const root: TNode = { children: new Map() };
  for (const [path, value] of entries) {
    let node = root;
    for (const step of path.split(".")) {
      const next: TNode = node.children.get(step) ?? { children: new Map() };
      node.children.set(step, next);
      node = next;
    }
    node.value = value;
  }
  return root.children.size ? plain(root) : {};
}

function jsonExample(hook: TTeamosHook, parts: TPart[]) {
  const record = nested(sentOf(parts).map(([path, part]) => [path, SAMPLES[part.kind] ?? `Example ${part.label}`]));
  const body = hook.records_path ? nested([[hook.records_path, ""]]) : record;
  let text = JSON.stringify(body, null, 2);
  // The list the hook reads holds the record: put where the empty value stands.
  if (hook.records_path) text = text.replace(/""/, () => JSON.stringify([record]));
  return [
    `curl -X POST "${hook.url}" \\`,
    `  -H "Authorization: Bearer ${SECRET}" \\`,
    `  -H "Content-Type: application/json" \\`,
    `  -d '${text.replaceAll("'", "'\\''")}'`,
  ].join("\n");
}

const escaped = (text: string) =>
  text.replaceAll("&", "&amp;").replaceAll('"', "&quot;").replaceAll("<", "&lt;").replaceAll(">", "&gt;");

function formExample(hook: TTeamosHook, parts: TPart[]) {
  return [
    `<form action="${escaped(hook.url)}" method="post" enctype="multipart/form-data">`,
    `  <input type="hidden" name="teamos_secret" value="${SECRET}" />`,
    ...sentOf(parts).map(([path, part]) => {
      const type = INPUT_TYPES[part.kind];
      return `  <label>${escaped(part.label.charAt(0).toUpperCase() + part.label.slice(1))} <input name="${escaped(path)}"${type ? ` type="${type}"` : ""} /></label>`;
    }),
    `  <label>File <input name="file" type="file" /></label>`,
    `  <button>Send</button>`,
    `</form>`,
  ].join("\n");
}

/** Whether a web form can fill the hook: it sends no signature, and its boxes have plain names, not paths. */
const takesForms = (hook: TTeamosHook, parts: TPart[]) =>
  hook.adapter === "json" && !("header" in hook.signature) && sentOf(parts).every(([path]) => !path.includes("."));

export function HookExample({ data, hook }: { data: TTeamosHooks; hook: TTeamosHook }) {
  const parts = partsOf(data, hook);
  const forms = takesForms(hook, parts);
  const [chosen, setChosen] = useState<string>("form");
  // A signed sender, and Notion, make their own requests: there is nothing to copy.
  if (hook.adapter === "notion" || "header" in hook.signature) return null;
  const form = forms && chosen === "form";
  const example = form ? formExample(hook, parts) : jsonExample(hook, parts);
  return (
    <section aria-labelledby="teamos-hook-example" className="flex flex-col gap-2">
      <div className="flex flex-wrap items-end justify-between gap-2">
        <div className="flex max-w-3xl flex-col gap-1">
          <h3 id="teamos-hook-example" className="text-body-md-medium text-primary">
            Example to copy
          </h3>
          <p className="text-body-sm-regular text-secondary">
            Put this hook's secret where it says {SECRET}.
            {form &&
              " Anyone who can open the page can read the secret, so on a public website send the form through your own server."}
          </p>
        </div>
        <div className="flex items-end gap-2">
          {forms && (
            <SelectField<string>
              label="Sent from"
              size="md"
              value={chosen}
              onValueChange={(value) => setChosen(value ?? "form")}
              options={[
                { value: "form", label: "A web form" },
                { value: "json", label: "Another system" },
              ]}
            />
          )}
          <Button
            variant="secondary"
            size="sm"
            stretch="auto"
            label="Copy"
            aria-label="Copy the example"
            onClick={() => void copy(example, "example")}
          />
        </div>
      </div>
      <pre className="overflow-x-auto rounded-md bg-layer-1 p-3 text-body-xs-regular text-primary">{example}</pre>
    </section>
  );
}
