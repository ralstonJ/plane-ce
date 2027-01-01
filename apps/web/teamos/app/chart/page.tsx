/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { observer } from "mobx-react";
import Link from "next/link";
import { useParams, useRouter, useSearchParams } from "next/navigation";
import useSWR from "swr";
import { Button } from "@makeplane/propel/components/button";
import { PageHead } from "@/components/core/page-title";
import { ChartModel } from "@/teamos/components/chart/chart-model";
import { ChartTree } from "@/teamos/components/chart/chart-tree";
import { PeopleTabs } from "@/teamos/components/people/people-tabs";
import { useTeamosPeople } from "@/teamos/hooks/use-teamos";
import type { TTeamosChart } from "@/teamos/types";

/** ?up= and ?down=: a count of levels, 1 when not given. */
const levels = (value: string | null) => {
  const n = Number.parseInt(value ?? "", 10);
  return Number.isFinite(n) && n >= 0 ? n : 1;
};

/** What the chart shows for the address: whom it centres on, and how many levels up and down. */
const chartView = (chart: TTeamosChart, asked: string | null, upParam: string | null, downParam: string | null) => {
  const model = new ChartModel(chart);
  const me = chart.me_id ?? null;
  const focus = model.byId.get(asked ?? "") ?? model.byId.get(me ?? "") ?? model.top();
  const above = focus ? model.managersAbove(focus.id).length : 0;
  const up = Math.min(levels(upParam), above);
  const down = levels(downParam);
  const top = focus ? (model.managersAbove(focus.id).slice(0, up).at(-1) ?? focus) : null;
  const deepest = top ? model.depthBelow(top.id) : 0;
  // Centred on me as a name of mine would centre it: one level up (when I have a manager), one down.
  const onMe = !!me && focus?.id === me && up === Math.min(1, model.managersAbove(me).length) && down === 1;
  return { model, me, focus, above, up, down, deepest, onMe };
};

/**
 * /:workspaceSlug/teamos/chart: the "My chart" tab of People, the org chart of today from where the reader is: their managers
 * above, their reports below. A person's name centres the chart on them. ?focus=<person id>&up=<n>&down=<n>
 * is what is shown, so a view has its own address.
 */
function ChartPage() {
  const { workspaceSlug } = useParams();
  const slug = workspaceSlug?.toString() ?? "";
  const router = useRouter();
  const searchParams = useSearchParams();
  const { getChart, getError, fetchChart } = useTeamosPeople();
  useSWR(slug ? `TEAMOS_CHART_${slug}` : null, () => fetchChart(slug), { revalidateOnFocus: false });
  const chart = getChart(slug);
  const error = getError(`chart:${slug}`);

  const asked = searchParams.get("focus");
  const view = chart ? chartView(chart, asked, searchParams.get("up"), searchParams.get("down")) : null;

  const show = (next: { focus: string; up: number; down: number }) =>
    router.push(`/${slug}/teamos/chart/?focus=${next.focus}&up=${next.up}&down=${next.down}`);
  const centre = (personId: string) => show({ focus: personId, up: 1, down: 1 });

  return (
    <>
      <PageHead title="People · My chart" />
      <div className="flex size-full flex-col gap-6 overflow-y-auto p-6">
        <PeopleTabs slug={slug} current="chart" />
        {!chart && error && (
          <p role="alert" className="text-body-sm-regular text-danger-primary">
            The org chart could not be read: {error.message}
          </p>
        )}
        {!chart && !error && <p className="text-body-sm-regular text-tertiary">Reading the org chart…</p>}
        {chart && view && !view.focus && <NobodyYet slug={slug} canEdit={chart.can_edit} />}
        {view?.focus && (
          <ChartView
            slug={slug}
            asked={asked}
            view={{ ...view, focus: view.focus }}
            canEdit={chart?.can_edit ?? false}
            show={show}
            centre={centre}
          />
        )}
      </div>
    </>
  );
}

/** An empty chart: who keeps it can add people. */
function NobodyYet({ slug, canEdit }: { slug: string; canEdit: boolean }) {
  return (
    <p className="text-body-sm-regular text-secondary">
      Nobody is in the org chart yet.
      {canEdit && (
        <>
          {" "}
          <Link href={`/${slug}/teamos/people/`} className="text-accent-primary hover:underline">
            Add people on the People page.
          </Link>
        </>
      )}
    </p>
  );
}

type TView = ReturnType<typeof chartView>;
type TShow = (next: { focus: string; up: number; down: number }) => void;

/** The chart centred on someone, with the buttons that move around it. */
function ChartView({
  slug,
  asked,
  view,
  canEdit,
  show,
  centre,
}: {
  slug: string;
  asked: string | null;
  view: TView & { focus: NonNullable<TView["focus"]> };
  canEdit: boolean;
  show: TShow;
  centre: (personId: string) => void;
}) {
  const { model, me, focus, above, up, down, deepest, onMe } = view;
  return (
    <>
      {!me && (
        <p role="status" className="max-w-2xl text-body-sm-regular text-secondary">
          You are not in the org chart, so it is shown from the top. Whoever keeps the chart can add you.
        </p>
      )}
      {asked && asked !== focus.id && (
        <p role="status" className="max-w-2xl text-body-sm-regular text-secondary">
          The person in this address is not in the org chart today.
        </p>
      )}
      <ChartTree
        workspaceSlug={slug}
        model={model}
        focus={focus}
        up={up}
        down={down}
        meId={me}
        canEdit={canEdit}
        onCentre={centre}
        toolbar={
          <>
            <Button
              variant="secondary"
              size="sm"
              stretch="auto"
              label="Centre on me"
              disabled={!me || onMe}
              onClick={() => me && centre(me)}
            />
            <Button
              variant="secondary"
              size="sm"
              stretch="auto"
              label="View up"
              disabled={up >= above}
              onClick={() => show({ focus: focus.id, up: up + 1, down })}
            />
            <Button
              variant="secondary"
              size="sm"
              stretch="auto"
              label="View down"
              disabled={up + down >= deepest}
              onClick={() => show({ focus: focus.id, up, down: down + 1 })}
            />
            <span className="mx-1 h-5 border-l border-subtle" />
          </>
        }
      />
    </>
  );
}

export default observer(ChartPage);
