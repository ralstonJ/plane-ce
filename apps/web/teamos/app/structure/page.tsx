/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import type { ReactNode } from "react";
import { observer } from "mobx-react";
import { useParams, useSearchParams } from "next/navigation";
import { useRouter } from "next/navigation";
import useSWR from "swr";
import { Tab, Tabs, TabsList, TabsPanel } from "@makeplane/propel/components/tabs";
import { PageHead } from "@/components/core/page-title";
import { ExportButton, ImportButton } from "@/teamos/components/setup-file";
import { levelWords } from "@/teamos/components/structure/common";
import { setupFileService } from "@/teamos/services/setup-file.service";
import { StructureDepartments } from "@/teamos/components/structure/departments";
import { StructureLevels } from "@/teamos/components/structure/levels";
import { StructureLogs } from "@/teamos/components/structure/logs";
import { StructurePermissions } from "@/teamos/components/structure/permissions";
import { StructureRoles } from "@/teamos/components/structure/roles";
import type { TRolesView } from "@/teamos/components/structure/roles";
import { useTeamosStructure } from "@/teamos/hooks/use-teamos";
import type { TTeamosStructure } from "@/teamos/types";

/** The parts of the structure, for the instance admin, who alone edits the org chart; everyone else has the Roles part alone. */
const PARTS = [
  ["roles", "Roles"],
  ["levels", "Levels"],
  ["departments", "Departments"],
  ["permissions", "Permissions"],
  ["logs", "Logs"],
] as const;
type TPart = (typeof PARTS)[number][0];
const isPart = (value: string | null): value is TPart => PARTS.some(([part]) => part === value);

/** The tab to show: the one asked for, if an editor; an editor with an empty structure starts at the levels. */
function pickPart(structure: TTeamosStructure | undefined, asked: string | null): TPart {
  if (!structure?.can_edit) return "roles";
  if (isPart(asked)) return asked;
  const empty = !structure.levels.length && !structure.roles.length;
  return empty ? "levels" : "roles";
}

/** The page's address for a part and a view; the defaults (Roles, as lines) are left out. */
function structureHref(slug: string, part: TPart, view: TRolesView): string {
  const query = new URLSearchParams();
  if (part !== "roles") query.set("part", part);
  if (view === "list") query.set("view", "list");
  const text = query.toString();
  return `/${slug}/teamos/structure/${text ? `?${text}` : ""}`;
}

type TEditorTabsProps = {
  slug: string;
  structure: TTeamosStructure;
  part: TPart;
  roles: ReactNode;
  onPart: (part: TPart) => void;
};

/** The instance admin's tabs: roles, levels, departments, permissions and the log. */
function EditorTabs({ slug, structure, part, roles, onPart }: TEditorTabsProps) {
  const words = levelWords(structure.terms);
  return (
    <Tabs
      variant="underline"
      value={part}
      onValueChange={(value) => {
        if (typeof value === "string" && isPart(value)) onPart(value);
      }}
    >
      <TabsList>
        {PARTS.map(([value, label]) => (
          <Tab key={value} value={value} label={value === "levels" ? words.Levels : label} />
        ))}
      </TabsList>
      <TabsPanel value="roles">
        <div className="pt-4">{roles}</div>
      </TabsPanel>
      <TabsPanel value="levels">
        <div className="pt-4">
          <StructureLevels workspaceSlug={slug} structure={structure} />
        </div>
      </TabsPanel>
      <TabsPanel value="departments">
        <div className="pt-4">
          <StructureDepartments workspaceSlug={slug} structure={structure} />
        </div>
      </TabsPanel>
      <TabsPanel value="permissions">
        <div className="pt-4">
          <StructurePermissions workspaceSlug={slug} structure={structure} />
        </div>
      </TabsPanel>
      <TabsPanel value="logs">
        <div className="pt-4">{part === "logs" && <StructureLogs workspaceSlug={slug} />}</div>
      </TabsPanel>
    </Tabs>
  );
}

/**
 * /:workspaceSlug/teamos/structure: the company's roles, as reporting lines or a list. The instance admin, who
 * alone edits the org chart, also has its levels, departments, permissions and the log of changes, as tabs;
 * everyone else reads the Roles part alone. ?part= opens a tab (Roles when it is not one they have);
 * ?view=list shows the roles as a list.
 */
function StructurePage() {
  const { workspaceSlug } = useParams();
  const slug = workspaceSlug?.toString() ?? "";
  const router = useRouter();
  const searchParams = useSearchParams();
  const asked = searchParams.get("part");
  const view: TRolesView = searchParams.get("view") === "list" ? "list" : "lines";
  const { getStructure, getError, fetchStructure } = useTeamosStructure();
  useSWR(slug ? `TEAMOS_STRUCTURE_${slug}` : null, () => fetchStructure(slug), {
    revalidateOnFocus: false,
  });
  const structure = getStructure(slug);
  const error = getError(slug);
  const part = pickPart(structure, asked);
  const open = (next: { part?: TPart; view?: TRolesView }) =>
    router.push(structureHref(slug, next.part ?? part, next.view ?? view));
  const roles = structure && (
    <StructureRoles workspaceSlug={slug} structure={structure} view={view} onView={(next) => open({ view: next })} />
  );

  return (
    <>
      <PageHead title="Org structure" />
      <div className="flex size-full flex-col gap-6 overflow-y-auto p-6">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <h1 className="text-h4-semibold text-primary">Org structure</h1>
          {structure?.can_edit && (
            <div className="flex flex-wrap gap-2">
              <ExportButton
                what="the org structure"
                fileName="org-structure"
                onExport={() => setupFileService.ofWorkspace(slug, "structure")}
              />
              <ImportButton
                what="an org structure"
                onImport={(file) => setupFileService.intoWorkspace(slug, "structure", file)}
                onDone={() => void fetchStructure(slug)}
              />
            </div>
          )}
        </div>
        {!structure && error && (
          <p role="alert" className="text-body-sm-regular text-danger-primary">
            The structure could not be read: {error.message}
          </p>
        )}
        {!structure && !error && <p className="text-body-sm-regular text-tertiary">Reading the structure…</p>}
        {structure && (
          <>
            {!structure.can_edit && (
              <p className="max-w-2xl rounded-md border border-subtle bg-layer-1 px-3 py-2 text-body-sm-regular text-secondary">
                {structure.edit_refusal} You can read the roles; ask the instance admin for a change.
              </p>
            )}
            {!structure.can_edit && <div className="flex flex-col gap-3">{roles}</div>}
            {structure.can_edit && (
              <EditorTabs
                slug={slug}
                structure={structure}
                part={part}
                roles={roles}
                onPart={(next) => open({ part: next })}
              />
            )}
          </>
        )}
      </div>
    </>
  );
}

export default observer(StructurePage);
