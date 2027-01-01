/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { useState } from "react";
import type { CSSProperties } from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import useSWR, { mutate } from "swr";
import { Button } from "@makeplane/propel/components/button";
import { SelectField } from "@makeplane/propel/components/select-field";
import { setToast } from "@plane/blocks/toast";
import { PageHead } from "@/components/core/page-title";
import {
  DashboardDialog,
  WIDTH_WORDS,
  WidgetBody,
  WidgetDialog,
  heightWords,
} from "@/teamos/components/dashboards/common";
import { NewDashboardDialog } from "@/teamos/components/dashboards/new-dashboard";
import { RowMenu } from "@/teamos/components/kpis/common";
import { StructureDialog } from "@/teamos/components/structure/common";
import { ExportButton, ImportButton } from "@/teamos/components/setup-file";
import { toTeamosError } from "@/teamos/services/api.service";
import { setupFileService } from "@/teamos/services/setup-file.service";
import { dashboardsService } from "@/teamos/services/dashboards.service";
import type { TTeamosDashboardDetail, TTeamosSetupFile, TTeamosWidget } from "@/teamos/types";

type TPlace = { id: string; width: number; height: number };

/** The widget in place i moves by `by` places, the others keep their order. */
function moved(layout: TPlace[], index: number, by: number): TPlace[] {
  const target = index + by;
  if (target < 0 || target >= layout.length) return layout;
  const next = [...layout];
  [next[index], next[target]] = [next[target], next[index]];
  return next;
}

/** The layout with one widget's width or height changed. */
function resized(layout: TPlace[], id: string, change: Partial<TPlace>): TPlace[] {
  return layout.map((p) => (p.id === id ? Object.assign({}, p, change) : p));
}

type TSetLayout = (layout: TPlace[] | null) => void;

/** What the dashboard is, and what the reader cannot tell from the page: that its project is not theirs, said once
 * for all its widgets, and whose it is when it is someone else's. Its project and who sees it are in its dialog. */
function DashboardInfo({ dashboard }: { dashboard: TTeamosDashboardDetail["dashboard"] }) {
  return (
    <div className="flex max-w-2xl flex-col gap-1">
      <h1 className="text-h4-semibold text-primary">{dashboard.name}</h1>
      {dashboard.description && <p className="text-body-sm-regular text-secondary">{dashboard.description}</p>}
      {dashboard.project?.hidden && (
        <p className="text-body-sm-medium text-secondary">
          Counts a project you are not a member of, so its widgets show you nothing
        </p>
      )}
      {!dashboard.mine && (
        <p className="text-body-xs-regular text-tertiary">
          {dashboard.owner ? `${dashboard.owner.name}'s dashboard` : "Its owner left"}
        </p>
      )}
    </div>
  );
}

/** What can be done with the dashboard while it is not being arranged: its actions behind one "more" button, so
 * the page starts with its widgets, and Export beside it. */
function DashboardActions({
  canEdit,
  canAdd,
  widgets,
  onAdd,
  onEditWidgets,
  setLayout,
  onEdit,
  onDelete,
  onCopy,
  fileName,
  onExport,
}: {
  canEdit: boolean;
  canAdd: boolean;
  widgets: TTeamosWidget[];
  onAdd: () => void;
  onEditWidgets: () => void;
  setLayout: TSetLayout;
  onEdit: () => void;
  onDelete: () => void;
  onCopy: () => void;
  fileName: string;
  onExport: () => Promise<TTeamosSetupFile>;
}) {
  const arrange = () => setLayout(widgets.map((w) => ({ id: w.id, width: w.width, height: w.height })));
  const items: { label: string; danger?: boolean; onClick: () => void }[] = [
    ...(canEdit ? [{ label: "Add a widget", onClick: onAdd }] : []),
    ...(canEdit && widgets.length > 0 ? [{ label: "Edit the widgets", onClick: onEditWidgets }] : []),
    ...(canEdit && widgets.length > 1 ? [{ label: "Arrange", onClick: arrange }] : []),
    ...(canEdit ? [{ label: "Edit the dashboard", onClick: onEdit }] : []),
    ...(canAdd ? [{ label: "Make a copy", onClick: onCopy }] : []),
    ...(canEdit ? [{ label: "Delete the dashboard", danger: true, onClick: onDelete }] : []),
  ];
  return (
    <div className="flex flex-wrap items-center gap-2">
      <ExportButton what="the dashboard" fileName={fileName} size="md" onExport={onExport} />
      {items.length > 0 && <RowMenu label="Actions for the dashboard" items={items} />}
    </div>
  );
}

/** The bar shown while the widgets are being arranged. */
function ArrangeBar({ saving, onSave, onCancel }: { saving: boolean; onSave: () => void; onCancel: () => void }) {
  return (
    <div className="flex flex-wrap items-center gap-2">
      <span className="text-body-sm-regular text-secondary">Move and size the widgets, then save the layout.</span>
      <Button variant="primary" size="md" stretch="auto" label="Save the layout" disabled={saving} onClick={onSave} />
      <Button variant="secondary" size="md" stretch="auto" label="Cancel" onClick={onCancel} />
    </div>
  );
}

/** The bar shown while the widgets have their Edit and Remove. */
function EditBar({ onAdd, onDone }: { onAdd: () => void; onDone: () => void }) {
  return (
    <div className="flex flex-wrap items-center gap-2">
      <Button variant="secondary" size="md" stretch="auto" label="Add a widget" onClick={onAdd} />
      <Button variant="primary" size="md" stretch="auto" label="Done" onClick={onDone} />
    </div>
  );
}

/** The controls that move and size one widget while the layout is being arranged. */
function PlaceControls({
  widget: w,
  index,
  layout,
  setLayout,
  choices,
}: {
  widget: TTeamosWidget;
  index: number;
  layout: TPlace[];
  setLayout: TSetLayout;
  choices: TTeamosDashboardDetail;
}) {
  return (
    <div className="flex flex-col gap-2">
      <div className="flex gap-1">
        <Button
          variant="secondary"
          size="sm"
          stretch="auto"
          label="Earlier"
          aria-label={`Move ${w.title} earlier`}
          disabled={index === 0}
          onClick={() => setLayout(moved(layout, index, -1))}
        />
        <Button
          variant="secondary"
          size="sm"
          stretch="auto"
          label="Later"
          aria-label={`Move ${w.title} later`}
          disabled={index === layout.length - 1}
          onClick={() => setLayout(moved(layout, index, 1))}
        />
      </div>
      <div className="flex flex-wrap gap-2">
        <SelectField<string>
          label="Width"
          width="fit"
          size="md"
          value={String(w.width)}
          onValueChange={(value) => setLayout(resized(layout, w.id, { width: Number(value) }))}
          options={choices.widths.map((n) => ({ value: String(n), label: WIDTH_WORDS[n] ?? String(n) }))}
        />
        <SelectField<string>
          label="Height"
          width="fit"
          size="md"
          value={String(w.height)}
          onValueChange={(value) => setLayout(resized(layout, w.id, { height: Number(value) }))}
          options={choices.heights.map((n) => ({ value: String(n), label: heightWords(n) }))}
        />
      </div>
    </div>
  );
}

/** One widget on the grid: its title, its buttons while the widgets are being edited, and its count or, while
 * arranging, its place controls. */
function WidgetTile({
  widget: w,
  index,
  layout,
  setLayout,
  editable,
  choices,
  workspaceSlug,
  dashboardId,
  onEdit,
  onRemove,
}: {
  widget: TTeamosWidget;
  index: number;
  layout: TPlace[] | null;
  setLayout: TSetLayout;
  editable: boolean;
  choices: TTeamosDashboardDetail;
  workspaceSlug: string;
  dashboardId: string;
  onEdit: (widget: TTeamosWidget) => void;
  onRemove: (widget: TTeamosWidget) => void;
}) {
  return (
    <li
      aria-label={w.title}
      className="flex min-w-0 flex-col gap-2 rounded-md border border-subtle bg-layer-1 p-4 md:col-span-(--w) md:row-span-(--h)"
      // Its size, from the medium breakpoint up; below it every widget takes the whole width.
      style={{ "--w": w.width, "--h": w.height } as CSSProperties}
    >
      <div className="flex items-start justify-between gap-2">
        <h2 className="truncate text-body-sm-medium text-primary" title={w.title}>
          {w.title}
        </h2>
        {editable && !layout && (
          <div className="flex flex-shrink-0 gap-1">
            <Button
              variant="ghost"
              size="sm"
              stretch="auto"
              label="Edit"
              aria-label={`Edit ${w.title}`}
              onClick={() => onEdit(w)}
            />
            <Button
              variant="ghost"
              size="sm"
              stretch="auto"
              label="Remove"
              aria-label={`Remove ${w.title}`}
              onClick={() => onRemove(w)}
            />
          </div>
        )}
      </div>
      {layout ? (
        <PlaceControls widget={w} index={index} layout={layout} setLayout={setLayout} choices={choices} />
      ) : (
        <WidgetBody
          workspaceSlug={workspaceSlug}
          dashboardId={dashboardId}
          widget={w}
          choices={choices}
          project={choices.dashboard.project}
        />
      )}
    </li>
  );
}

/** The dialogs that change, copy and delete the dashboard, and add, change and remove its widgets. */
function DashboardDialogs({
  slug,
  id,
  data,
  editing,
  setEditing,
  copying,
  setCopying,
  deleting,
  setDeleting,
  widget,
  setWidget,
  removing,
  setRemoving,
  reload,
}: {
  slug: string;
  id: string;
  data: TTeamosDashboardDetail;
  editing: boolean;
  setEditing: (open: boolean) => void;
  copying: boolean;
  setCopying: (open: boolean) => void;
  deleting: boolean;
  setDeleting: (open: boolean) => void;
  widget: TTeamosWidget | "new" | null;
  setWidget: (widget: TTeamosWidget | "new" | null) => void;
  removing: TTeamosWidget | null;
  setRemoving: (widget: TTeamosWidget | null) => void;
  reload: () => Promise<unknown>;
}) {
  const router = useRouter();
  const dashboard = data.dashboard;
  const widgets = dashboard.widgets ?? [];
  return (
    <>
      <DashboardDialog
        open={editing}
        dashboard={dashboard}
        choices={data}
        onClose={() => setEditing(false)}
        save={async (input) => {
          await dashboardsService.change(slug, id, input);
          setToast({ type: "success", title: "Saved the dashboard" });
          await reload();
        }}
      />
      <DashboardDialog
        open={copying}
        dashboard={null}
        choices={data}
        starts={[
          {
            id: `copy:${dashboard.id}`,
            label: `A copy of "${dashboard.name}"`,
            name: `Copy of ${dashboard.name}`,
            project: dashboard.project?.id,
            description: `A dashboard of your own with a copy of each of its ${widgets.length} widgets, which you then change as you like. This one stays as it is.`,
          },
        ]}
        start={`copy:${dashboard.id}`}
        onClose={() => setCopying(false)}
        save={async (input) => {
          const answer = await dashboardsService.add(slug, input);
          setToast({ type: "success", title: `Made the dashboard "${answer.dashboard.name}"` });
          await mutate(`TEAMOS_DASHBOARDS_${slug}`);
          setCopying(false);
          router.push(`/${slug}/teamos/dashboards/${answer.dashboard.id}/`);
        }}
      />
      <WidgetDialog
        open={widget !== null}
        widget={widget === "new" ? null : widget}
        choices={data}
        onClose={() => setWidget(null)}
        save={async (input) => {
          if (widget === "new") {
            const answer = await dashboardsService.addWidget(slug, id, input);
            setToast({ type: "success", title: `Added "${answer.widget.title}"` });
          } else if (widget) {
            await dashboardsService.changeWidget(slug, id, widget.id, input);
            setToast({ type: "success", title: "Saved the widget" });
          }
          await reload();
        }}
      />
      <StructureDialog
        open={removing !== null}
        title={`Remove "${removing?.title ?? ""}"`}
        submitLabel="Remove the widget"
        danger
        onClose={() => setRemoving(null)}
        onSubmit={async () => {
          if (!removing) return;
          const answer = await dashboardsService.removeWidget(slug, id, removing.id);
          setToast({ type: "success", title: answer.done });
          await reload();
        }}
      >
        <p className="text-body-sm-regular text-secondary">
          The widget goes from this dashboard. The work items it counted stay as they are.
        </p>
      </StructureDialog>
      <StructureDialog
        open={deleting}
        title={`Delete "${dashboard.name}"`}
        submitLabel="Delete the dashboard"
        danger
        onClose={() => setDeleting(false)}
        onSubmit={async () => {
          const answer = await dashboardsService.remove(slug, id);
          setToast({ type: "success", title: answer.done });
          await mutate(`TEAMOS_DASHBOARDS_${slug}`);
          router.push(`/${slug}/teamos/dashboards/`);
        }}
      >
        <p className="text-body-sm-regular text-secondary">
          {dashboard.sharing === "workspace"
            ? "The dashboard and its widgets go, for everyone it is shared with. The work items stay as they are."
            : "The dashboard and its widgets go. The work items stay as they are."}
        </p>
      </StructureDialog>
    </>
  );
}

/** The widgets as the grid shows them: in the layout being arranged, if any, else as saved. */
function shownWidgets(widgets: TTeamosWidget[], layout: TPlace[] | null): TTeamosWidget[] {
  if (!layout) return widgets;
  const byId = new Map(widgets.map((w) => [w.id, w]));
  return layout.flatMap((p) => {
    const w = byId.get(p.id);
    return w ? [Object.assign({}, w, { width: p.width, height: p.height })] : [];
  });
}

/** One dashboard once it has been read: its header, its widgets and its dialogs. */
function DashboardView({
  slug,
  id,
  data,
  reload,
}: {
  slug: string;
  id: string;
  data: TTeamosDashboardDetail;
  reload: () => Promise<unknown>;
}) {
  const [editing, setEditing] = useState(false);
  const [copying, setCopying] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [widget, setWidget] = useState<TTeamosWidget | "new" | null>(null);
  const [removing, setRemoving] = useState<TTeamosWidget | null>(null);
  const [layout, setLayout] = useState<TPlace[] | null>(null);
  // Whether the widgets show their Edit and Remove: not while the dashboard is only read.
  const [editingWidgets, setEditingWidgets] = useState(false);
  const [savingLayout, setSavingLayout] = useState(false);

  const dashboard = data.dashboard;
  const widgets = dashboard.widgets ?? [];
  const shown = shownWidgets(widgets, layout);

  const saveLayout = async () => {
    if (!layout) return;
    setSavingLayout(true);
    try {
      await dashboardsService.change(slug, id, { layout });
      setToast({ type: "success", title: "Saved the layout" });
      setLayout(null);
      await reload();
    } catch (failure) {
      setToast({ type: "error", title: "The layout was not saved", message: toTeamosError(failure).message });
    } finally {
      setSavingLayout(false);
    }
  };

  return (
    <>
      <div className="flex flex-wrap items-start justify-between gap-4">
        <DashboardInfo dashboard={dashboard} />
        {layout ? (
          <ArrangeBar saving={savingLayout} onSave={() => void saveLayout()} onCancel={() => setLayout(null)} />
        ) : editingWidgets && widgets.length > 0 ? (
          <EditBar onAdd={() => setWidget("new")} onDone={() => setEditingWidgets(false)} />
        ) : (
          <DashboardActions
            canEdit={dashboard.can_edit}
            canAdd={data.can_add}
            widgets={widgets}
            onAdd={() => setWidget("new")}
            onEditWidgets={() => setEditingWidgets(true)}
            setLayout={setLayout}
            onEdit={() => setEditing(true)}
            onDelete={() => setDeleting(true)}
            onCopy={() => setCopying(true)}
            fileName={`dashboard-${dashboard.name.toLowerCase().replace(/[^a-z0-9]+/g, "-")}`}
            onExport={() => setupFileService.ofDashboard(slug, dashboard.id)}
          />
        )}
      </div>

      {widgets.length === 0 ? (
        <p className="text-body-sm-regular text-secondary">
          {dashboard.can_edit
            ? "No widgets yet: add one with Add a widget."
            : "No widgets yet: its owner has not added any."}
        </p>
      ) : (
        <ol
          aria-label="Widgets"
          className="grid grid-cols-1 gap-4 md:grid-cols-12"
          style={{ gridAutoRows: "minmax(8rem, auto)" }}
        >
          {shown.map((w, index) => (
            <WidgetTile
              key={w.id}
              widget={w}
              index={index}
              layout={layout}
              setLayout={setLayout}
              editable={dashboard.can_edit && editingWidgets}
              choices={data}
              workspaceSlug={slug}
              dashboardId={id}
              onEdit={setWidget}
              onRemove={setRemoving}
            />
          ))}
        </ol>
      )}

      <DashboardDialogs
        slug={slug}
        id={id}
        data={data}
        editing={editing}
        setEditing={setEditing}
        copying={copying}
        setCopying={setCopying}
        deleting={deleting}
        setDeleting={setDeleting}
        widget={widget}
        setWidget={setWidget}
        removing={removing}
        setRemoving={setRemoving}
        reload={reload}
      />
    </>
  );
}

/** The dashboards the person sees as tabs, to go from one to the next; the one shown is marked. Whoever may add
 * dashboards has "New dashboard" after the last tab. */
function DashboardTabs({ slug, id }: { slug: string; id: string }) {
  const [adding, setAdding] = useState(false);
  // The key of /teamos/dashboards, which opens the first of them, so the two share one reading.
  const { data } = useSWR(slug ? `TEAMOS_DASHBOARDS_${slug}` : null, () => dashboardsService.list(slug));
  const tab = "shrink-0 border-b-2 px-3 py-2 text-body-sm-medium whitespace-nowrap";
  return (
    // The tabs scroll sideways; "New dashboard" stays at the end of the row, in sight.
    <nav aria-label="Dashboards" className="flex shrink-0 items-center border-b border-subtle">
      <div className="flex min-w-0 flex-1 gap-1 overflow-x-auto">
        {(data?.dashboards ?? []).map((d) => (
          <Link
            key={d.id}
            href={`/${slug}/teamos/dashboards/${d.id}/`}
            aria-current={d.id === id ? "page" : undefined}
            className={`${tab} ${
              d.id === id
                ? "border-accent-strong text-accent-primary"
                : "border-transparent text-secondary hover:text-primary"
            }`}
          >
            {d.name}
          </Link>
        ))}
      </div>
      {data?.can_add && (
        <span className="ml-2 shrink-0">
          <ImportButton
            what="a dashboard"
            onImport={(file) => setupFileService.dashboards(slug, file)}
            onDone={() => void mutate(`TEAMOS_DASHBOARDS_${slug}`)}
          />
        </span>
      )}
      {data?.can_add && (
        <button
          type="button"
          className="ml-2 shrink-0 rounded-md border border-subtle px-2 py-1 text-body-xs-medium whitespace-nowrap text-secondary hover:bg-layer-1"
          onClick={() => setAdding(true)}
        >
          + New dashboard
        </button>
      )}
      {data && <NewDashboardDialog slug={slug} open={adding} list={data} onClose={() => setAdding(false)} />}
    </nav>
  );
}

/**
 * /:workspaceSlug/teamos/dashboards/:dashboardId: one dashboard, its widgets on a grid twelve columns wide, each
 * counting for the person looking. Whoever may change it adds, edits and removes widgets, and arranges them
 * (their order, width and height), then saves the layout at once.
 */
export default function DashboardPage() {
  const { workspaceSlug, dashboardId } = useParams();
  const slug = workspaceSlug?.toString() ?? "";
  const id = dashboardId?.toString() ?? "";
  const key = slug && id ? `TEAMOS_DASHBOARD_${slug}_${id}` : null;
  const { data, error } = useSWR<TTeamosDashboardDetail>(key, () => dashboardsService.detail(slug, id));

  const reload = () => mutate(key);
  const dashboard = data?.dashboard;

  return (
    <>
      <PageHead title={dashboard?.name ?? "Dashboard"} />
      <div className="flex size-full flex-col gap-6 overflow-y-auto p-6">
        <DashboardTabs slug={slug} id={id} />
        {error && (
          <p role="alert" className="text-body-sm-regular text-danger-primary">
            The dashboard could not be read: {toTeamosError(error).message}
          </p>
        )}
        {!data && !error && <p className="text-body-sm-regular text-tertiary">Reading the dashboard…</p>}
        {data && dashboard && <DashboardView slug={slug} id={id} data={data} reload={reload} />}
      </div>
    </>
  );
}
