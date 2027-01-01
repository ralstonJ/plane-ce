/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { useEffect, useState } from "react";
import { useParams, useRouter } from "next/navigation";
import useSWR from "swr";
import { Button } from "@makeplane/propel/components/button";
import { PageHead } from "@/components/core/page-title";
import { NewDashboardDialog } from "@/teamos/components/dashboards/new-dashboard";
import { ImportButton } from "@/teamos/components/setup-file";
import { dashboardsService } from "@/teamos/services/dashboards.service";
import { setupFileService } from "@/teamos/services/setup-file.service";

/**
 * /:workspaceSlug/teamos/dashboards: opens the first dashboard the person sees (their own come first), whose page
 * has a tab for each of the others. With none to open, it says so and offers "New dashboard".
 */
export default function DashboardsPage() {
  const { workspaceSlug } = useParams();
  const slug = workspaceSlug?.toString() ?? "";
  const router = useRouter();
  const [adding, setAdding] = useState(false);
  const { data, error, mutate } = useSWR(slug ? `TEAMOS_DASHBOARDS_${slug}` : null, () => dashboardsService.list(slug));
  const first = data?.dashboards[0]?.id;

  useEffect(() => {
    if (first) router.replace(`/${slug}/teamos/dashboards/${first}/`);
  }, [first, router, slug]);

  return (
    <>
      <PageHead title="Dashboards" />
      <div className="flex size-full flex-col gap-4 overflow-y-auto p-6">
        <h1 className="text-h4-semibold text-primary">Dashboards</h1>
        {error && (
          <p role="alert" className="text-body-sm-regular text-danger-primary">
            The dashboards could not be read: {(error as Error).message}
          </p>
        )}
        {((!data && !error) || first) && <p className="text-body-sm-regular text-tertiary">Opening the dashboards…</p>}
        {data && !first && (
          <>
            <p className="max-w-2xl text-body-sm-regular text-secondary">
              There is no dashboard to open yet. {data.can_add ? "" : "Only an admin of the workspace adds dashboards."}
            </p>
            {data.can_add && (
              <Button
                variant="primary"
                size="md"
                stretch="auto"
                label="New dashboard"
                onClick={() => setAdding(true)}
              />
            )}
            {data.can_add && (
              <ImportButton
                what="a dashboard"
                size="md"
                onImport={(file) => setupFileService.dashboards(slug, file)}
                onDone={() => void mutate()}
              />
            )}
            <NewDashboardDialog slug={slug} open={adding} list={data} onClose={() => setAdding(false)} />
          </>
        )}
      </div>
    </>
  );
}
