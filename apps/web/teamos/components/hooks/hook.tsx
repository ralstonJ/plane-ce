/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

/**
 * One hook's page, plainest first: what it does, its address and secret, what goes where, an example to copy
 * (example.tsx), and what was sent to it, newest first, each with its result; a refused one with the reason the
 * sender got, and what was sent when it was kept. What few hooks need is under Advanced settings (source.tsx).
 */

import { useState } from "react";
import type { ReactNode } from "react";
import Link from "next/link";
import { useNavigate } from "react-router";
import useSWR from "swr";
import { Badge } from "@makeplane/propel/components/badge";
import { Button } from "@makeplane/propel/components/button";
import {
  Dialog,
  DialogActions,
  DialogBody,
  DialogContent,
  DialogHeader,
  DialogHeading,
  DialogMain,
  DialogTitle,
} from "@makeplane/propel/components/dialog";
import { SelectField } from "@makeplane/propel/components/select-field";
import { setToast } from "@plane/blocks/toast";
import { renderFormattedDate } from "@plane/utils";
import { PageError } from "@/teamos/components/page-error";
import { StructureTable, cell } from "@/teamos/components/structure/common";
import { toTeamosError } from "@/teamos/services/api.service";
import type { TTeamosDeliveries, TTeamosDelivery, TTeamosDeliveryDetail, TTeamosDeliveryResult } from "@/teamos/types";
import { HookExample, WhatGoesWhere, whatItDoes } from "./example";
import { RESULT_BADGES, RESULT_LABELS, copy, hooksService, useHookActions, useHooks, when } from "./hooks";
import { HookSource } from "./source";
import { ImportFileButton } from "./table";

const ALL = "all";
const PAGE = 50;

/** A delivery's size, in bytes or KB. */
const sizeOf = (bytes: number) => (bytes < 1024 ? `${bytes} bytes` : `${Math.round(bytes / 1024)} KB`);

/** What was sent, as it was sent, or laid out when it is JSON. */
function laidOut(body: string): string {
  try {
    return JSON.stringify(JSON.parse(body), null, 2);
  } catch {
    return body;
  }
}

function WorkItemLink({ delivery }: { delivery: TTeamosDelivery }) {
  const item = delivery.work_item;
  if (!item) return <>—</>;
  return (
    <span className="flex flex-col">
      <Link href={item.url} className="whitespace-nowrap text-accent-primary hover:underline">
        {item.key}
      </Link>
      <span className="text-body-xs-regular text-tertiary">
        {item.name}
        {item.gone ? ` (${item.gone})` : ""}
      </span>
    </span>
  );
}

/** What is known of a delivery: when, its result, how it came, its work item, sender and size. */
function DeliveryFacts({ delivery: last }: { delivery: TTeamosDelivery | null }) {
  const rows: [string, ReactNode][] = last
    ? [
        ["When", when(last.at)],
        ["Result", `${RESULT_LABELS[last.result]} (${last.status})`],
        ["Came", last.channel === "pull" ? "Pulled by the hook" : "Sent to the hook"],
        ...(last.reason ? ([["Reason", last.reason]] as [string, string][]) : []),
        ...(last.code ? ([["Code", last.code]] as [string, string][]) : []),
        ["Work item", <WorkItemLink key="item" delivery={last} />],
        ["Sender's id", last.external_id ?? "—"],
        ["From", last.sender ?? "—"],
        ["Size", sizeOf(last.size)],
      ]
    : [];
  return (
    <dl className="grid grid-cols-[max-content_1fr] gap-x-4 gap-y-2 text-body-sm-regular">
      {rows.map(([label, value]) => (
        <div key={label} className="contents">
          <dt className="text-tertiary">{label}</dt>
          <dd className="break-words text-primary">{value}</dd>
        </div>
      ))}
    </dl>
  );
}

/** What was sent in a delivery, once read: as it was sent, or why it was not kept. */
function SentBody({ data, error }: { data: TTeamosDeliveryDetail | undefined; error: Error | undefined }) {
  return (
    <div className="flex flex-col gap-1">
      <p className="text-body-sm-medium text-primary">What was sent</p>
      {error && (
        <p role="alert" className="text-body-sm-regular text-danger-primary">
          {toTeamosError(error).message}
        </p>
      )}
      {!error && !data && <p className="text-body-sm-regular text-tertiary">Loading…</p>}
      {data && data.body === null && <p className="text-body-sm-regular text-tertiary">{data.body_note}</p>}
      {data && data.body !== null && (
        <pre className="max-h-96 overflow-auto rounded-md bg-layer-1 p-3 text-body-xs-regular text-primary">
          {laidOut(data.body)}
        </pre>
      )}
    </div>
  );
}

// ---- one delivery ---------------------------------------------------------------------------------------------
function DeliveryDialog({
  workspaceSlug,
  projectId,
  hookId,
  delivery,
  onClose,
}: {
  workspaceSlug: string;
  projectId: string;
  hookId: string;
  delivery: TTeamosDelivery | null;
  onClose: () => void;
}) {
  // The last delivery opened stays in the dialog while it closes, so it does not empty as it fades.
  const [last, setLast] = useState<TTeamosDelivery | null>(delivery);
  if (delivery && delivery !== last) setLast(delivery);
  const { data, error } = useSWR<TTeamosDeliveryDetail>(
    last ? `TEAMOS_HOOK_DELIVERY_${last.id}` : null,
    () => hooksService.delivery(workspaceSlug, projectId, hookId, last!.id),
    { revalidateOnFocus: false }
  );
  return (
    <Dialog
      open={delivery !== null}
      onOpenChange={(isOpen) => {
        if (!isOpen) onClose();
      }}
    >
      <DialogContent size="lg">
        <DialogMain>
          <DialogHeader>
            <DialogHeading>
              <DialogTitle>{last ? `The submission of ${when(last.at)}` : "The submission"}</DialogTitle>
            </DialogHeading>
          </DialogHeader>
          <DialogBody tabIndex={0}>
            <div className="flex flex-col gap-4">
              <DeliveryFacts delivery={last} />
              <SentBody data={data} error={error} />
            </div>
          </DialogBody>
        </DialogMain>
        <DialogActions>
          <Button variant="primary" size="md" stretch="auto" label="Close" onClick={onClose} />
        </DialogActions>
      </DialogContent>
    </Dialog>
  );
}

/** How many of each result there are: "3 created, 1 refused." */
const countWords = (counts: TTeamosDeliveries["counts"]) => {
  const said = (["created", "updated", "refused", "ignored"] as const)
    .filter((result) => counts[result])
    .map((result) => `${counts[result]} ${result}`);
  return said.length ? `${said.join(", ")}.` : "Everything sent to this hook, newest first.";
};

// ---- the log ---------------------------------------------------------------------------------------------------
export function DeliveryLog({
  workspaceSlug,
  projectId,
  hookId,
}: {
  workspaceSlug: string;
  projectId: string;
  hookId: string;
}) {
  const [result, setResult] = useState<TTeamosDeliveryResult | typeof ALL>(ALL);
  // The older pages hang on the first page they continue: when that page is fetched again (newer deliveries came in,
  // "Reload", another filter), they no longer follow on from it and are dropped, and a page that arrives late for a
  // first page that has gone is not shown.
  const [older, setOlder] = useState<{ after: TTeamosDeliveries; deliveries: TTeamosDelivery[]; more: boolean } | null>(
    null
  );
  const [loading, setLoading] = useState(false);
  const [open, setOpen] = useState<TTeamosDelivery | null>(null);
  const filter = result === ALL ? undefined : result;
  const { data, error, mutate } = useSWR(`TEAMOS_HOOK_DELIVERIES_${hookId}_${result}`, () =>
    hooksService.deliveries(workspaceSlug, projectId, hookId, { result: filter, limit: PAGE })
  );
  const continued = data && older?.after === data ? older : null;
  const shown = [...(data?.deliveries ?? []), ...(continued?.deliveries ?? [])];
  // A column nothing shown has a value for is left out.
  const ids = shown.some((delivery) => delivery.external_id);
  const reasons = shown.some((delivery) => delivery.reason);
  const hasMore = continued ? continued.more : (data?.more ?? false);

  const choose = (value: TTeamosDeliveryResult | typeof ALL) => {
    setResult(value);
    setOlder(null);
  };

  const reload = async () => {
    setOlder(null);
    await mutate();
  };

  const loadMore = async () => {
    const last = shown[shown.length - 1];
    if (!data || !last) return;
    const after = data;
    setLoading(true);
    try {
      const page = await hooksService.deliveries(workspaceSlug, projectId, hookId, {
        result: filter,
        before: last.at,
        limit: PAGE,
      });
      setOlder((current) => ({
        after,
        deliveries: [...(current?.after === after ? current.deliveries : []), ...page.deliveries],
        more: page.more,
      }));
    } catch (failure) {
      setToast({ type: "error", title: "Not loaded", message: toTeamosError(failure).message });
    } finally {
      setLoading(false);
    }
  };

  return (
    <section aria-labelledby="teamos-hook-log" className="flex flex-col gap-3">
      <div className="flex flex-wrap items-end justify-between gap-2">
        <div className="flex flex-col gap-1">
          <h3 id="teamos-hook-log" className="text-body-md-medium text-primary">
            Recent submissions
          </h3>
          <p className="text-body-sm-regular text-secondary">
            {data ? countWords(data.counts) : "Everything sent to this hook, newest first."}
          </p>
        </div>
        <div className="flex items-end gap-2">
          <SelectField<string>
            label="Show"
            size="md"
            value={result}
            onValueChange={(value) => choose((value as TTeamosDeliveryResult) ?? ALL)}
            options={[
              { value: ALL, label: "Everything" },
              { value: "created", label: "Created" },
              { value: "updated", label: "Updated" },
              { value: "refused", label: "Refused" },
              { value: "ignored", label: "Ignored" },
            ]}
          />
          <Button variant="secondary" size="sm" stretch="auto" label="Reload" onClick={() => void reload()} />
        </div>
      </div>
      {error && <PageError error={error} />}
      {!error && !data && <p className="text-body-sm-regular text-tertiary">Loading…</p>}
      {data && (
        <StructureTable
          head={["When", "Result", "Work item", ...(ids ? ["Sender's id"] : []), ...(reasons ? ["Why"] : []), ""]}
          empty={
            result === ALL
              ? "Nothing has been sent yet. Try the example above."
              : `Nothing ${RESULT_LABELS[result].toLowerCase()}.`
          }
        >
          {shown.map((delivery) => (
            <tr key={delivery.id}>
              <td className={`${cell} whitespace-nowrap`}>{when(delivery.at)}</td>
              <td className={cell}>
                <span className="flex items-center gap-2 whitespace-nowrap">
                  <Badge variant={RESULT_BADGES[delivery.result]} size="sm" label={RESULT_LABELS[delivery.result]} />
                  {delivery.channel === "pull" && <Badge variant="neutral" size="sm" label="Pulled" />}
                </span>
              </td>
              <td className={cell}>
                <WorkItemLink delivery={delivery} />
              </td>
              {ids && <td className={`${cell} break-words`}>{delivery.external_id ?? "—"}</td>}
              {reasons && (
                <td className={`${cell} ${delivery.result === "refused" ? "text-danger-primary" : ""}`}>
                  {delivery.reason ?? "—"}
                </td>
              )}
              <td className={cell}>
                <Button
                  variant="ghost"
                  size="sm"
                  stretch="auto"
                  label="Details"
                  aria-label={`The submission of ${when(delivery.at)}`}
                  onClick={() => setOpen(delivery)}
                />
              </td>
            </tr>
          ))}
        </StructureTable>
      )}
      {hasMore && (
        <div>
          <Button
            variant="secondary"
            size="sm"
            stretch="auto"
            label="Show older"
            loading={loading}
            onClick={() => void loadMore()}
          />
        </div>
      )}
      <DeliveryDialog
        workspaceSlug={workspaceSlug}
        projectId={projectId}
        hookId={hookId}
        delivery={open}
        onClose={() => setOpen(null)}
      />
    </section>
  );
}

// ---- the page --------------------------------------------------------------------------------------------------
export function TeamosHookPage({
  workspaceSlug,
  projectId,
  hookId,
}: {
  workspaceSlug: string;
  projectId: string;
  hookId: string;
}) {
  const navigate = useNavigate();
  const list = `/${workspaceSlug}/settings/projects/${projectId}/hooks/`;
  const { data, error, mutate } = useHooks(workspaceSlug, projectId);
  const actions = useHookActions(
    workspaceSlug,
    projectId,
    data,
    () => mutate(),
    () => void navigate(list)
  );

  if (error) return <PageError error={error} />;
  if (!data) return <p className="text-body-sm-regular text-tertiary">Loading the hook…</p>;
  const hook = data.hooks.find((h) => h.id === hookId);
  if (!hook)
    return (
      <PageError
        error={`There is no such hook in the ${data.project.name} project: it may have been removed. The project's hooks are under Hooks in its settings.`}
      />
    );
  const signed = hook.adapter === "notion" || "header" in hook.signature;

  return (
    <div className="flex flex-col gap-6">
      <section aria-labelledby="teamos-hook" className="flex flex-col gap-4">
        <Link href={list} className="text-body-sm-regular text-accent-primary hover:underline">
          ← The hooks of {data.project.name}
        </Link>
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div className="flex max-w-3xl flex-col gap-1">
            <h2 id="teamos-hook" className="flex items-center gap-2 text-body-md-medium text-primary">
              {hook.name}
              {hook.paused && <Badge variant="warning" size="sm" label="Paused" />}
            </h2>
            <p className="text-body-sm-regular text-primary">{whatItDoes(data, hook)}</p>
            {hook.about && <p className="text-body-sm-regular text-tertiary">{hook.about}</p>}
            {hook.template_removed && (
              <p role="alert" className="text-body-sm-regular text-danger-primary">
                The template this hook filled was removed, so it takes nothing: choose another with Edit.
              </p>
            )}
            {hook.paused && (
              <p className="text-body-sm-regular text-secondary">
                Paused: anything sent is refused until it is turned back on.
              </p>
            )}
          </div>
          <div className="flex flex-wrap gap-2">
            {/* A file's rows are plain records, as a hook that reads JSON takes them. */}
            {hook.adapter === "json" && (
              <ImportFileButton
                workspaceSlug={workspaceSlug}
                projectId={projectId}
                hook={hook}
                onDone={() => void mutate()}
              />
            )}
            <Button variant="secondary" size="sm" stretch="auto" label="Edit" onClick={() => actions.edit(hook)} />
            <Button
              variant="secondary"
              size="sm"
              stretch="auto"
              label={hook.paused ? "Turn on" : "Pause"}
              onClick={() => void actions.pause(hook)}
            />
            <Button
              variant="secondary"
              size="sm"
              stretch="auto"
              label="New secret"
              onClick={() => actions.newSecret(hook)}
            />
            <Button variant="danger" size="sm" stretch="auto" label="Remove" onClick={() => actions.remove(hook)} />
          </div>
        </div>
        <dl className="grid grid-cols-[max-content_1fr] gap-x-4 gap-y-2 text-body-sm-regular">
          <dt className="text-tertiary">Send to</dt>
          <dd className="flex flex-wrap items-center gap-2 text-primary">
            <code className="break-all">{hook.url}</code>
            <Button
              variant="ghost"
              size="sm"
              stretch="auto"
              label="Copy"
              aria-label="Copy the address"
              onClick={() => void copy(hook.url, "address")}
            />
          </dd>
          <dt className="text-tertiary">Secret</dt>
          <dd className="text-primary">
            {signed
              ? "Not needed: the sender signs what it sends (Advanced settings, below)."
              : `Ends in …${hook.secret_hint}, made ${renderFormattedDate(hook.secret_made_at)}. It works as this hook's password, and is shown only when it is made. Lost it? Make a new one with New secret.`}
          </dd>
        </dl>
      </section>
      <section aria-labelledby="teamos-hook-parts" className="flex flex-col gap-2">
        <h3 id="teamos-hook-parts" className="text-body-md-medium text-primary">
          What goes where
        </h3>
        <WhatGoesWhere data={data} hook={hook} />
      </section>
      <HookExample data={data} hook={hook} />
      <DeliveryLog workspaceSlug={workspaceSlug} projectId={projectId} hookId={hook.id} />
      <HookSource
        workspaceSlug={workspaceSlug}
        projectId={projectId}
        data={data}
        hook={hook}
        refresh={() => mutate()}
      />
      {actions.dialogs}
    </div>
  );
}
