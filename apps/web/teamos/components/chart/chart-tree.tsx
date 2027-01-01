/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { useEffect, useMemo, useState } from "react";
import type { ReactNode } from "react";
import { sortBy } from "lodash-es";
import { observer } from "mobx-react";
import Link from "next/link";
import { Button } from "@makeplane/propel/components/button";
import { SelectField } from "@makeplane/propel/components/select-field";
import { setToast } from "@plane/blocks/toast";
import { PersonAvatar } from "@/teamos/components/people/person-avatar";
import { StructureDialog } from "@/teamos/components/structure/common";
import { useTeamosPeople } from "@/teamos/hooks/use-teamos";
import { toTeamosError } from "@/teamos/services/api.service";
import type { TTeamosChartCard, TTeamosChartDepartment, TTeamosPeopleRole, TTeamosPersonReview } from "@/teamos/types";
import { ChartCanvas, useCanvasTree } from "./chart-canvas";
import type { TCanvasNode } from "./chart-canvas";
import type { ChartModel } from "./chart-model";
import { DEPARTMENT_BOX_CLASS, DepartmentBox } from "./department-box";

const FOLLOW = "role-map";

/** A level's place on the ladder; a person whose level has no rank comes last. */
const rankOf = (p: TTeamosChartCard) => p.level.rank ?? Number.POSITIVE_INFINITY;

/** A box of My chart: a person, or a department's own box over the people of it where it starts. */
type TChartBox =
  | { kind: "person"; person: TTeamosChartCard }
  | { kind: "department"; department: TTeamosChartDepartment };

/** A change of manager: `to` null is "follow the role map again". */
type TMove = { person: TTeamosChartCard; to: TTeamosChartCard | null };

/** What a move saves, once the server's check has answered. */
type TPlan = { body: object; department: string | null };

/**
 * The roles someone moved under `to` may take in `to`'s department: active, below `to`'s level. The likeliest first:
 * a role that reports to `to`'s own role, then one on the person's own level, then by name.
 */
function rolesUnder(roles: TTeamosPeopleRole[], person: TTeamosChartCard, to: TTeamosChartCard) {
  const score = (r: TTeamosPeopleRole) =>
    (r.reports_to_role_id === to.role?.id ? 0 : 2) + (r.level.rank === person.level.rank ? 0 : 1);
  return sortBy(
    roles.filter((r) => r.department.id === to.department?.id && r.is_active && r.level.rank > rankOf(to)),
    [score, (r) => r.name.toLowerCase()]
  );
}

type TChartTreeProps = {
  workspaceSlug: string;
  model: ChartModel;
  /** The person the chart is centred on. */
  focus: TTeamosChartCard;
  /** How many levels of managers above them, and of reports below them, are shown. */
  up: number;
  down: number;
  meId: string | null;
  /** The instance admin, who alone edits the org chart, moves people on it. */
  canEdit: boolean;
  onCentre: (personId: string) => void;
  /** Buttons of the page's own, at the start of the chart's toolbar. */
  toolbar?: ReactNode;
};

/**
 * My chart's tree (chart-canvas.tsx): drawn from the highest manager on screen, with everyone under them. The
 * branches open `up` levels down to the centred person and `down` more below them; the deeper ones start folded,
 * and each folds and unfolds. Where a department starts, the person's box names it. The instance admin moves a
 * person under another manager by dragging their box there, or from the side panel; a confirmation, read from the
 * server first (`?review=1`), says who their manager will be before it is saved. An observer: it reads the people
 * store's roles, which arrive after it is drawn.
 */
export const ChartTree = observer(ChartTreeView);

function ChartTreeView({ workspaceSlug, model, focus, up, down, meId, canEdit, onCentre, toolbar }: TChartTreeProps) {
  const { save, fetchChart, fetchPeople, getPeople } = useTeamosPeople();
  // The roles a move into another department may give, which the people listing has for an editor.
  const roles = getPeople(workspaceSlug)?.roles;
  useEffect(() => {
    if (canEdit && !roles) void fetchPeople(workspaceSlug).catch(() => undefined);
  }, [canEdit, roles, fetchPeople, workspaceSlug]);
  const above = model.managersAbove(focus.id).slice(0, up);
  const top = above.at(-1) ?? focus;
  const windowKey = `${focus.id}:${up}:${down}`;

  /**
   * Everyone under the top of the view, by name under each manager. Where a person's department is not their
   * manager's, it starts there: a box of the department's own stands over them and the others of it under the same
   * manager, its lead first.
   */
  const nodes = useMemo<TCanvasNode<TChartBox>[]>(() => {
    const out: TCanvasNode<TChartBox>[] = [];
    const seen = new Set<string>();
    const departmentBox = (department: TTeamosChartDepartment, parentId: string | null) => {
      const id = `department:${department.id}:${parentId ?? "top"}`;
      out.push({ id, parentId, item: { kind: "department", department } });
      return id;
    };
    const walk = (p: TTeamosChartCard, parentId: string | null) => {
      if (seen.has(p.id)) return;
      seen.add(p.id);
      out.push({ id: p.id, parentId, item: { kind: "person", person: p } });
      const reports = model.reportsOf(p.id).filter((r) => !seen.has(r.id));
      const groups = new Map<string, TTeamosChartCard[]>();
      for (const report of reports) {
        const department = model.startsDepartment(report);
        if (department) groups.set(department.id, [...(groups.get(department.id) ?? []), report]);
      }
      const placed = new Set<string>();
      for (const report of reports) {
        const department = model.startsDepartment(report);
        if (!department) {
          walk(report, p.id);
          continue;
        }
        if (placed.has(department.id)) continue;
        placed.add(department.id);
        const box = departmentBox(department, p.id);
        const members = groups.get(department.id) ?? [];
        const lead = members.filter((m) => m.id === department.lead_person_id);
        for (const member of [...lead, ...members.filter((m) => m.id !== department.lead_person_id)]) walk(member, box);
      }
    };
    const start = model.startsDepartment(top);
    walk(top, start ? departmentBox(start, null) : null);
    return out;
  }, [model, top]);
  const tree = useCanvasTree(nodes);

  /** The branches past the view's depth start folded; a department's box is not a level of people. */
  const folded = useMemo(() => {
    const out = new Set<string>();
    const walk = (id: string, depth: number) => {
      const kids = tree.below.get(id) ?? [];
      if (!kids.length) return;
      if (depth >= up + down) out.add(id);
      else for (const kid of kids) walk(kid.id, kid.item.kind === "person" ? depth + 1 : depth);
    };
    walk(top.id, 0);
    return out;
  }, [tree, top.id, up, down]);
  const [state, setState] = useState<{ key: string; collapsed: Set<string> } | null>(null);
  const collapsed = state?.key === windowKey ? state.collapsed : folded;
  const setCollapsed = (next: Set<string>) => setState({ key: windowKey, collapsed: next });

  const [selected, setSelected] = useState<string | null>(null);
  const [move, setMove] = useState<TMove | null>(null);
  const startMove = (next: TMove) => setMove(next);
  const selectedPerson = selected ? model.byId.get(selected) : undefined;

  /** May `person` report to `manager`: someone on a higher level, and not one of those under them. */
  const mayReportTo = (person: TTeamosChartCard, manager: TTeamosChartCard) =>
    manager.id !== person.id &&
    rankOf(manager) < rankOf(person) &&
    !model.reportsUnder(person.id).some((p) => p.id === manager.id);

  const confirm = async (plan: TPlan | null) => {
    if (!move) return;
    if (!plan) throw new Error("The move has not been checked yet, or it cannot be made: see above.");
    await save(workspaceSlug, move.person.id, plan.body);
    await fetchChart(workspaceSlug).catch(() => undefined);
    // Their new branch stays open, so they are seen where they went.
    if (move.to) setCollapsed(new Set([...collapsed].filter((id) => id !== move.to?.id)));
    setSelected(move.person.id);
    setToast({
      type: "success",
      title: `Moved ${move.person.full_name}`,
      message: move.to
        ? `They now report to ${move.to.full_name}${plan.department ? `, in ${plan.department}` : ""}.`
        : "Their manager follows the role map again.",
    });
  };

  const levelLine = (p: TTeamosChartCard) => {
    const reports = model.reportsOf(p.id).length;
    const count = reports ? `${reports} direct report${reports === 1 ? "" : "s"}` : "No direct reports";
    return [p.level.name, count].join(" · ");
  };

  return (
    <div className="flex flex-col gap-2">
      <ChartCanvas
        label="Org chart"
        tree={tree}
        boxWidth={272}
        boxHeight={112}
        fitKey={windowKey}
        labelOf={(b) =>
          b.kind === "department"
            ? `${b.department.name}, department`
            : [b.person.full_name, b.person.role?.name, b.person.level.name].filter(Boolean).join(", ")
        }
        nameOf={(b) => (b.kind === "department" ? b.department.name : b.person.full_name)}
        counts={(b) => b.kind === "person"}
        boxClass={(b) =>
          b.kind === "department"
            ? DEPARTMENT_BOX_CLASS
            : b.person.id === focus.id && "border-accent-strong bg-accent-subtle"
        }
        box={(b) =>
          b.kind === "department" ? (
            <DepartmentBox department={b.department} />
          ) : (
            <PersonCard
              person={b.person}
              focus={b.person.id === focus.id}
              isMe={b.person.id === meId}
              line={levelLine(b.person)}
              profile={`/${workspaceSlug}/teamos/people/${b.person.id}/`}
              onCentre={() => onCentre(b.person.id)}
            />
          )
        }
        collapsed={collapsed}
        onCollapsedChange={setCollapsed}
        selected={selected}
        onSelect={setSelected}
        draggable={(b) => canEdit && b.kind === "person"}
        mayDrop={(b, to) => b.kind === "person" && to.kind === "person" && mayReportTo(b.person, to.person)}
        onDrop={(b, to) => {
          if (b.kind !== "person" || to.kind !== "person" || b.person.manager_id === to.person.id) return;
          startMove({ person: b.person, to: to.person });
        }}
        toolbar={toolbar}
        side={
          selectedPerson && (
            <PersonPanel
              workspaceSlug={workspaceSlug}
              person={selectedPerson}
              manager={selectedPerson.manager_id ? (model.byId.get(selectedPerson.manager_id) ?? null) : null}
              line={levelLine(selectedPerson)}
              canEdit={canEdit}
              candidates={model.chart.people.filter((p) => mayReportTo(selectedPerson, p))}
              onCentre={() => onCentre(selectedPerson.id)}
              onMove={(to) => startMove({ person: selectedPerson, to })}
              onClose={() => setSelected(null)}
            />
          )
        }
      />
      <p className="text-body-xs-regular text-tertiary">
        Drag the background to move around; Ctrl or ⌘ with the wheel zooms.
        {canEdit && " Drag a person onto someone else to change their manager, or click them and use the side panel."}
      </p>
      {move && (
        <MoveDialog
          workspaceSlug={workspaceSlug}
          move={move}
          from={move.person.manager_id ? (model.byId.get(move.person.manager_id) ?? null) : null}
          reports={model.reportsUnder(move.person.id).length}
          roles={roles}
          onClose={() => setMove(null)}
          onConfirm={confirm}
        />
      )}
    </div>
  );
}

type TMoveAnswer = { review?: TTeamosPersonReview; error?: string; plan?: TPlan };

/**
 * The server's answer to a move before anything is saved (`?review=1`), and the role it gives in another department:
 * the body to save with it, or the reason it is refused.
 */
function useMoveReview({
  workspaceSlug,
  move,
  roles,
}: {
  workspaceSlug: string;
  move: TMove;
  roles: TTeamosPeopleRole[] | undefined;
}) {
  const { review } = useTeamosPeople();
  const { person, to } = move;
  const changesDepartment = !!to && to.department?.id !== person.department?.id;
  const choices = useMemo(
    () => (changesDepartment && to && roles ? rolesUnder(roles, person, to) : []),
    [changesDepartment, to, roles, person]
  );
  const [roleId, setRoleId] = useState<string | null>(null);
  const role = choices.find((r) => r.id === roleId) ?? choices[0];
  const [answer, setAnswer] = useState<TMoveAnswer | null>(null);

  useEffect(() => {
    let live = true;
    setAnswer(null);
    const check = async () => {
      if (!changesDepartment) {
        const body = { reports_to_person_id: to?.id ?? null };
        return { body, review: await review(workspaceSlug, person.id, body) };
      }
      if (!role) return null;
      // Their manager follows the role map when the new role already puts them under `to`; else `to` is chosen.
      const mapped = { role_id: role.id, reports_to_person_id: null };
      const byMap = await review(workspaceSlug, person.id, mapped);
      if (byMap.manager?.id === to?.id) return { body: mapped, review: byMap };
      const chosen = { role_id: role.id, reports_to_person_id: to?.id ?? null };
      return { body: chosen, review: await review(workspaceSlug, person.id, chosen) };
    };
    check()
      .then((result) => {
        if (!live || !result) return null;
        setAnswer({
          review: result.review,
          plan: { body: result.body, department: changesDepartment ? (to?.department?.name ?? null) : null },
        });
        return result;
      })
      .catch((error: unknown) => live && setAnswer({ error: toTeamosError(error).message }));
    return () => {
      live = false;
    };
  }, [review, workspaceSlug, person.id, to, changesDepartment, role]);

  return { changesDepartment, choices, role, setRoleId, answer };
}

/** The confirmation of a move: what it changes, as the server answers it, and Move to save it. */
function MoveDialog({
  workspaceSlug,
  move,
  from,
  reports,
  roles,
  onClose,
  onConfirm,
}: {
  workspaceSlug: string;
  move: TMove;
  from: TTeamosChartCard | null;
  reports: number;
  roles: TTeamosPeopleRole[] | undefined;
  onClose: () => void;
  onConfirm: (plan: TPlan | null) => Promise<void>;
}) {
  const checked = useMoveReview({ workspaceSlug, move, roles });
  return (
    <StructureDialog
      open
      title="Change their manager?"
      submitLabel="Move"
      onClose={onClose}
      onSubmit={() => onConfirm(checked.answer?.plan ?? null)}
    >
      <MoveSummary move={move} from={from} reports={reports} roles={roles} {...checked} />
    </StructureDialog>
  );
}

/**
 * What a move changes, as the server answers it before anything is saved (`?review=1`): who their manager will be
 * (for "follow the role map", the role map's choice), or the reason it is refused. A department comes with a role,
 * so a move under someone in another department gives them a role there too, chosen here, the likeliest first.
 */
function MoveSummary({
  move,
  from,
  reports,
  roles,
  changesDepartment,
  choices,
  role,
  setRoleId,
  answer,
}: {
  move: TMove;
  from: TTeamosChartCard | null;
  reports: number;
  roles: TTeamosPeopleRole[] | undefined;
} & ReturnType<typeof useMoveReview>) {
  const { person, to } = move;
  const was = from ? from.full_name : "no one";
  const manager = answer?.review?.manager;
  return (
    <div className="flex flex-col gap-3 text-body-sm-regular text-primary">
      {changesDepartment && (
        <MoveRoleChoice move={move} roles={roles} choices={choices} role={role} setRoleId={setRoleId} />
      )}
      {(!changesDepartment || role) && !answer && <p className="text-secondary">Checking the move…</p>}
      {answer?.error && (
        <p role="alert" className="text-danger-primary">
          {answer.error}
        </p>
      )}
      {answer?.review && (
        <p>
          {person.full_name} will report to {manager ? manager.full_name : "no one"} instead of {was}
          {to ? "." : ", as the role map says."}
        </p>
      )}
      {reports > 0 && <MoveReportsNote person={person} reports={reports} changesDepartment={changesDepartment} />}
      <p className="text-secondary">
        {changesDepartment ? "Their role and department change today." : "Their role stays the same."} It is logged, and
        shows on their profile.
      </p>
    </div>
  );
}

/** A move into another department: the role they take there. */
function MoveRoleChoice({
  move,
  roles,
  choices,
  role,
  setRoleId,
}: {
  move: TMove;
  roles: TTeamosPeopleRole[] | undefined;
  choices: TTeamosPeopleRole[];
  role: TTeamosPeopleRole | undefined;
  setRoleId: (roleId: string | null) => void;
}) {
  const { person, to } = move;
  const department = to?.department?.name ?? "";
  return (
    <div className="flex flex-col gap-2">
      <p>
        {to?.full_name} is in {department}, so {person.full_name} moves to {department} too, with a role there instead
        of &quot;{person.role?.name ?? "—"}&quot;.
      </p>
      {!roles && <p className="text-secondary">Reading the roles…</p>}
      {roles && !choices.length && (
        <p role="alert" className="text-danger-primary">
          {department} has no active role below {to?.full_name}&apos;s level. Add one on the Structure page first.
        </p>
      )}
      {choices.length > 0 && (
        <SelectField<string>
          label={`Role in ${department}`}
          size="md"
          value={role?.id ?? ""}
          onValueChange={(value) => setRoleId(value ?? null)}
          options={choices.map((r) => ({ value: r.id, label: `${r.name} · ${r.level.name}` }))}
        />
      )}
    </div>
  );
}

/** What happens to the people under someone who moves. */
function MoveReportsNote({
  person,
  reports,
  changesDepartment,
}: {
  person: TTeamosChartCard;
  reports: number;
  changesDepartment: boolean;
}) {
  return changesDepartment ? (
    <p>
      The people under them stay with the role &quot;{person.role?.name ?? "—"}&quot;, under whoever the role map says,
      unless their manager was chosen by hand.
    </p>
  ) : (
    <p>{reports === 1 ? "The person under them moves" : `The ${reports} people under them move`} with them.</p>
  );
}

function PersonCard({
  person,
  focus,
  isMe,
  line,
  profile,
  onCentre,
}: {
  person: TTeamosChartCard;
  focus: boolean;
  isMe: boolean;
  line: string;
  profile: string;
  onCentre: () => void;
}) {
  return (
    <div aria-current={focus ? "true" : undefined} className="flex size-full items-start gap-3 px-3 py-2">
      <PersonAvatar person={person} size="md" />
      <div className="flex min-w-0 flex-1 flex-col">
        <button
          type="button"
          onClick={(event) => {
            event.stopPropagation();
            onCentre();
          }}
          aria-label={`Centre the chart on ${person.full_name}`}
          className="truncate text-left text-body-sm-medium text-primary hover:underline"
        >
          {person.full_name}
          {isMe ? " (you)" : ""}
        </button>
        <span className="truncate text-body-xs-regular text-secondary">{person.role?.name ?? "—"}</span>
        <span className="truncate text-body-xs-regular text-tertiary">{line}</span>
        {focus && (
          <Link
            href={profile}
            onClick={(event) => event.stopPropagation()}
            className="w-fit text-body-xs-medium text-accent-primary hover:underline"
          >
            Profile
          </Link>
        )}
      </div>
    </div>
  );
}

/** The side panel of a person: who they are in the chart, and for the instance admin, their manager. */
function PersonPanel({
  workspaceSlug,
  person,
  manager,
  line,
  canEdit,
  candidates,
  onCentre,
  onMove,
  onClose,
}: {
  workspaceSlug: string;
  person: TTeamosChartCard;
  manager: TTeamosChartCard | null;
  line: string;
  canEdit: boolean;
  candidates: TTeamosChartCard[];
  onCentre: () => void;
  onMove: (to: TTeamosChartCard | null) => void;
  onClose: () => void;
}) {
  // Someone who follows the role map starts on "Whoever the role map says", so it is not offered as a move.
  const current = person.manager_chosen && person.manager_id ? person.manager_id : FOLLOW;
  const [choice, setChoice] = useState(current);
  useEffect(() => setChoice(current), [person.id, current]);
  const facts: [string, string][] = [
    ["Role", person.role?.name ?? "—"],
    ["Department", person.department?.name ?? "—"],
    ["Level", line],
    ["Manager", manager?.full_name ?? "No one"],
  ];
  return (
    <aside
      aria-label={`The person ${person.full_name}`}
      className="flex w-80 shrink-0 flex-col gap-3 rounded-md border border-subtle bg-layer-1 p-4"
    >
      <div className="flex items-start justify-between gap-2">
        <div className="flex items-center gap-2">
          <PersonAvatar person={person} size="md" />
          <h3 className="text-body-md-medium text-primary">{person.full_name}</h3>
        </div>
        <Button variant="secondary" size="sm" stretch="auto" label="Close" onClick={onClose} />
      </div>
      <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-body-sm-regular">
        {facts.map(([label, value]) => (
          <div key={label} className="contents">
            <dt className="text-tertiary">{label}</dt>
            <dd className="text-primary">{value}</dd>
          </div>
        ))}
      </dl>
      <div className="flex flex-wrap gap-2">
        <Link
          href={`/${workspaceSlug}/teamos/people/${person.id}/`}
          className="text-body-sm-medium text-accent-primary hover:underline"
        >
          Profile
        </Link>
        <button type="button" onClick={onCentre} className="text-body-sm-medium text-accent-primary hover:underline">
          Centre the chart here
        </button>
      </div>
      {canEdit && (
        <div className="flex flex-col gap-2 border-t border-subtle pt-3">
          <SelectField<string>
            label="Move under"
            hint="Only people on a higher level, and none under this person."
            size="md"
            value={choice}
            onValueChange={(value) => setChoice(value ?? FOLLOW)}
            options={[
              { value: FOLLOW, label: "Whoever the role map says" },
              ...candidates.map((p) => ({ value: p.id, label: `${p.full_name} · ${p.role?.name ?? "—"}` })),
            ]}
          />
          <Button
            variant="primary"
            size="sm"
            stretch="auto"
            label="Move…"
            disabled={choice === current}
            onClick={() => onMove(choice === FOLLOW ? null : (candidates.find((p) => p.id === choice) ?? null))}
          />
        </div>
      )}
    </aside>
  );
}
