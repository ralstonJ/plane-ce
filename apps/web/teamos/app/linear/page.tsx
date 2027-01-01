/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { observer } from "mobx-react";
import { useParams } from "react-router";
import { ImportsOutline } from "@makeplane/propel/icons";
import { Breadcrumbs } from "@plane/blocks/breadcrumb";
import { BreadcrumbLink } from "@/components/common/breadcrumb-link";
import { PageHead } from "@/components/core/page-title";
import { SettingsContentWrapper } from "@/components/settings/content-wrapper";
import { SettingsPageHeader } from "@/components/settings/page-header";
import { useProject } from "@/hooks/store/use-project";
import { TeamosLinearImport } from "@/teamos/components/linear/linear";

/**
 * /:workspaceSlug/settings/projects/:projectId/linear: bringing a Linear team into the project, inside Plane's
 * project settings (teamos/routes.ts nests it in Plane's own layouts). Only an admin of the project, or of the
 * workspace, opens it; anyone else gets the reason.
 */
function LinearImportSettingsPage() {
  const { workspaceSlug, projectId } = useParams();
  const { currentProjectDetails } = useProject();
  const header = (
    <SettingsPageHeader
      leftItem={
        <Breadcrumbs>
          <Breadcrumbs.Item
            component={
              <BreadcrumbLink label="Import from Linear" icon={<ImportsOutline className="size-4 text-tertiary" />} />
            }
          />
        </Breadcrumbs>
      }
    />
  );
  return (
    <SettingsContentWrapper header={header}>
      <PageHead
        title={currentProjectDetails?.name ? `${currentProjectDetails.name} - Import from Linear` : undefined}
      />
      <TeamosLinearImport workspaceSlug={workspaceSlug ?? ""} projectId={projectId ?? ""} />
    </SettingsContentWrapper>
  );
}

export default observer(LinearImportSettingsPage);
