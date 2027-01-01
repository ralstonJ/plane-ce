/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import type { DragEvent, KeyboardEvent, PointerEvent as ReactPointerEvent, ReactNode } from "react";
import { Button } from "@makeplane/propel/components/button";
import { cn } from "@plane/utils";

const GAP_X = 24;
const GAP_Y = 64;
const PAD = 32;
/** How far out one zooms, unless the whole chart needs less to fit its frame. */
const MIN_ZOOM = 0.2;
const MAX_ZOOM = 2;

/** One box of the chart: its id, the id of the box it hangs under (null or unknown: a top), and what it shows. */
export type TCanvasNode<T> = { id: string; parentId: string | null; item: T };

type TView = { x: number; y: number; k: number };
type TPlaced<T> = { node: TCanvasNode<T>; x: number; y: number; depth: number; children: TPlaced<T>[] };

/** The zoom at which the whole chart is in its frame, however wide it is; never more than 100%. */
const fitZoom = (frame: HTMLElement, chart: { width: number; height: number }) =>
  Math.max(
    Number.EPSILON,
    Math.min((frame.clientWidth - PAD) / chart.width, (frame.clientHeight - PAD) / chart.height, 1)
  );

/** The tree of the nodes: each one's children, in the order given, and the tops. */
export function useCanvasTree<T>(nodes: TCanvasNode<T>[]) {
  return useMemo(() => {
    const byId = new Map(nodes.map((node) => [node.id, node]));
    const below = new Map<string, TCanvasNode<T>[]>();
    for (const node of nodes) {
      if (node.parentId && node.parentId !== node.id && byId.has(node.parentId)) {
        below.set(node.parentId, [...(below.get(node.parentId) ?? []), node]);
      }
    }
    const tops = nodes.filter((node) => !node.parentId || node.parentId === node.id || !byId.has(node.parentId));
    /** Every node under this one, at any depth. */
    const under = (id: string): TCanvasNode<T>[] => {
      const out: TCanvasNode<T>[] = [];
      const seen = new Set<string>([id]);
      const walk = (from: string) => {
        for (const child of below.get(from) ?? []) {
          if (seen.has(child.id)) continue;
          seen.add(child.id);
          out.push(child);
          walk(child.id);
        }
      };
      walk(id);
      return out;
    };
    return { byId, below, tops, under };
  }, [nodes]);
}

export type TCanvasTree<T> = ReturnType<typeof useCanvasTree<T>>;

/** Where each visible box goes: a parent centred over its children; a folded node's branch is not drawn. */
function layout<T>(tree: TCanvasTree<T>, collapsed: Set<string>, w: number, h: number) {
  const placed: TPlaced<T>[] = [];
  const seen = new Set<string>();
  const place = (node: TCanvasNode<T>, depth: number, left: number): { at: TPlaced<T>; width: number } => {
    seen.add(node.id);
    const at: TPlaced<T> = { node, x: left, y: PAD + depth * (h + GAP_Y), depth, children: [] };
    placed.push(at);
    const kids = collapsed.has(node.id) ? [] : (tree.below.get(node.id) ?? []).filter((n) => !seen.has(n.id));
    if (!kids.length) return { at, width: w };
    let cursor = left;
    for (const kid of kids) {
      const next = place(kid, depth + 1, cursor);
      at.children.push(next.at);
      cursor += next.width + GAP_X;
    }
    const span = cursor - GAP_X - left;
    if (span < w) {
      // Children narrower than their parent: centred under it.
      const shift = (w - span) / 2;
      const move = (n: TPlaced<T>) => {
        n.x += shift;
        n.children.forEach(move);
      };
      at.children.forEach(move);
    }
    at.x = (at.children[0].x + at.children[at.children.length - 1].x) / 2;
    return { at, width: Math.max(w, span) };
  };
  let cursor = PAD;
  for (const top of tree.tops) {
    if (seen.has(top.id)) continue;
    cursor += place(top, 0, cursor).width + GAP_X * 2;
  }
  const width = Math.max(...placed.map((n) => n.x + w), 0) + PAD;
  const height = Math.max(...placed.map((n) => n.y + h), 0) + PAD;
  return { placed, width, height };
}

type TChartCanvasProps<T> = {
  /** The chart's accessible name. */
  label: string;
  tree: TCanvasTree<T>;
  /** A box's size, in the chart's own pixels. */
  boxWidth: number;
  boxHeight: number;
  /** What a box says to a screen reader, and the short name a fold button uses. */
  labelOf: (item: T) => string;
  nameOf: (item: T) => string;
  box: (item: T) => ReactNode;
  /** Whether a box counts in the number a folded branch shows (a department's own box does not, say). */
  counts?: (item: T) => boolean;
  /** Extra classes for a box (its outline when it is the centre, say). */
  boxClass?: (item: T) => string | false | undefined;
  /** The folded nodes: their branches are not drawn. */
  collapsed: Set<string>;
  onCollapsedChange: (collapsed: Set<string>) => void;
  selected: string | null;
  onSelect: (id: string) => void;
  /** Whether boxes (or which) may be dragged and dropped on; `mayDrop` says where to, `onDrop` asks to move one there. */
  draggable: boolean | ((item: T) => boolean);
  mayDrop: (dragged: T, target: T) => boolean;
  onDrop: (dragged: T, target: T) => void;
  /** Buttons of the page's own, before the chart's. */
  toolbar?: ReactNode;
  /** Shown beside the chart, such as the selected node's side panel. */
  side?: ReactNode;
  /** When it changes, the chart fits the screen again. */
  fitKey?: string;
};

/**
 * A tree drawn top down as boxes joined by lines, which folds and unfolds branch by branch, zooms (the buttons, or
 * Ctrl or ⌘ with the wheel), pans (drag the background, or the wheel) and fits the screen. A box may be dragged
 * onto another: the page says where it may go, and what a drop does. Structure's role chart and My chart draw
 * theirs with it.
 */
export function ChartCanvas<T>({
  label,
  tree,
  boxWidth: W,
  boxHeight: H,
  labelOf,
  nameOf,
  box,
  boxClass,
  counts,
  collapsed,
  onCollapsedChange,
  selected,
  onSelect,
  draggable,
  mayDrop,
  onDrop,
  toolbar,
  side,
  fitKey,
}: TChartCanvasProps<T>) {
  const [view, setView] = useState<TView>({ x: 0, y: 0, k: 1 });
  const [dragging, setDragging] = useState<string | null>(null);
  const [over, setOver] = useState<string | null>(null);
  const viewport = useRef<HTMLDivElement>(null);
  const pan = useRef<{ x: number; y: number; id: number } | null>(null);
  const fitted = useRef<string | null>(null);

  const chart = useMemo(() => layout(tree, collapsed, W, H), [tree, collapsed, W, H]);

  const fit = useCallback(() => {
    const frame = viewport.current;
    if (!frame) return;
    const k = fitZoom(frame, chart);
    setView({
      k,
      x: (frame.clientWidth - chart.width * k) / 2,
      y: Math.max(0, (frame.clientHeight - chart.height * k) / 2),
    });
  }, [chart]);

  // The whole chart on screen the first time it is drawn, and each time the page asks.
  useLayoutEffect(() => {
    const key = fitKey ?? "";
    if (fitted.current === key || !chart.placed.length) return;
    fitted.current = key;
    fit();
  }, [fit, fitKey, chart.placed.length]);

  /** Zoom by `factor`, keeping the point (px, py) of the frame where it is. */
  const zoomAt = useCallback(
    (factor: number, px?: number, py?: number) => {
      const frame = viewport.current;
      if (!frame) return;
      const whole = fitZoom(frame, chart);
      setView((now) => {
        // As far out as the whole chart, and never a jump in when it is already further out (a branch was folded).
        const least = Math.min(MIN_ZOOM, whole, now.k);
        const k = Math.min(MAX_ZOOM, Math.max(least, now.k * factor));
        const cx = px ?? frame.clientWidth / 2;
        const cy = py ?? frame.clientHeight / 2;
        return { k, x: cx - ((cx - now.x) * k) / now.k, y: cy - ((cy - now.y) * k) / now.k };
      });
    },
    [chart]
  );

  // The wheel pans; with Ctrl or ⌘ (and a trackpad's pinch) it zooms. Not passive, so the page does not scroll too.
  useEffect(() => {
    const frame = viewport.current;
    if (!frame) return;
    const wheel = (event: WheelEvent) => {
      event.preventDefault();
      if (event.ctrlKey || event.metaKey) {
        const at = frame.getBoundingClientRect();
        zoomAt(Math.exp(-event.deltaY * 0.002), event.clientX - at.left, event.clientY - at.top);
      } else {
        setView((now) => ({ ...now, x: now.x - event.deltaX, y: now.y - event.deltaY }));
      }
    };
    frame.addEventListener("wheel", wheel, { passive: false });
    return () => frame.removeEventListener("wheel", wheel);
  }, [zoomAt]);

  const startPan = (event: ReactPointerEvent<HTMLDivElement>) => {
    if (event.button !== 0 || (event.target as HTMLElement).closest("[data-chart-box]")) return;
    pan.current = { x: event.clientX, y: event.clientY, id: event.pointerId };
    event.currentTarget.setPointerCapture(event.pointerId);
  };
  const panning = (event: ReactPointerEvent<HTMLDivElement>) => {
    const from = pan.current;
    if (!from || from.id !== event.pointerId) return;
    pan.current = { ...from, x: event.clientX, y: event.clientY };
    setView((now) => ({ ...now, x: now.x + event.clientX - from.x, y: now.y + event.clientY - from.y }));
  };
  const endPan = () => {
    pan.current = null;
  };

  const toggle = (id: string) => {
    const next = new Set(collapsed);
    if (next.has(id)) next.delete(id);
    else next.add(id);
    onCollapsedChange(next);
  };

  const movable = (item: T) => (typeof draggable === "function" ? draggable(item) : draggable);
  const dragged = dragging ? tree.byId.get(dragging) : undefined;
  const canDrop = (target: TCanvasNode<T>) =>
    !!dragged && dragged.id !== target.id && movable(target.item) && mayDrop(dragged.item, target.item);
  const hiddenUnder = (id: string) => tree.under(id).filter((n) => counts?.(n.item) ?? true).length;
  const endDrag = () => {
    setDragging(null);
    setOver(null);
  };

  const percent = Math.round(view.k * 100);
  const small = { variant: "secondary", size: "sm", stretch: "auto" } as const;

  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap items-center gap-2" role="toolbar" aria-label={`${label}: view`}>
        {toolbar}
        <Button {...small} label="Expand all" onClick={() => onCollapsedChange(new Set())} />
        <Button {...small} label="Collapse all" onClick={() => onCollapsedChange(new Set(tree.below.keys()))} />
        <span className="mx-1 h-5 border-l border-subtle" />
        <Button {...small} label="−" aria-label="Zoom out" onClick={() => zoomAt(1 / 1.2)} />
        <Button
          {...small}
          label={`${percent}%`}
          aria-label={`Zoom: ${percent}%. Back to 100%`}
          onClick={() => zoomAt(1 / view.k)}
        />
        <Button {...small} label="+" aria-label="Zoom in" onClick={() => zoomAt(1.2)} />
        <Button {...small} label="Fit to screen" onClick={fit} />
      </div>
      <div className="flex min-h-0 gap-3">
        <div
          ref={viewport}
          role="tree"
          aria-label={label}
          className="relative h-[70vh] min-w-0 flex-1 cursor-grab touch-none overflow-hidden rounded-md border border-subtle bg-surface-2 select-none active:cursor-grabbing"
          onPointerDown={startPan}
          onPointerMove={panning}
          onPointerUp={endPan}
          onPointerCancel={endPan}
        >
          <div
            className="absolute top-0 left-0 origin-top-left"
            style={{
              width: chart.width,
              height: chart.height,
              transform: `translate(${view.x}px, ${view.y}px) scale(${view.k})`,
            }}
          >
            <svg width={chart.width} height={chart.height} className="pointer-events-none absolute inset-0" aria-hidden>
              {chart.placed.flatMap((at) =>
                at.children.map((child) => {
                  const fromX = at.x + W / 2;
                  const fromY = at.y + H;
                  const mid = fromY + GAP_Y / 2;
                  return (
                    <path
                      key={child.node.id}
                      d={`M ${fromX} ${fromY} V ${mid} H ${child.x + W / 2} V ${child.y}`}
                      fill="none"
                      className="stroke-current text-tertiary"
                      strokeWidth={1}
                    />
                  );
                })
              )}
            </svg>
            {chart.placed.map((at) => {
              const { node } = at;
              const kids = tree.below.get(node.id)?.length ?? 0;
              const folded = collapsed.has(node.id);
              const target = dragging !== null && dragging !== node.id;
              const name = nameOf(node.item);
              return (
                <div
                  key={node.id}
                  data-chart-box
                  role="treeitem"
                  aria-level={at.depth + 1}
                  aria-selected={selected === node.id}
                  aria-expanded={kids ? !folded : undefined}
                  aria-label={labelOf(node.item)}
                  tabIndex={0}
                  draggable={movable(node.item)}
                  onDragStart={(event: DragEvent<HTMLDivElement>) => {
                    event.dataTransfer.setData("text/plain", node.id);
                    event.dataTransfer.effectAllowed = "move";
                    setDragging(node.id);
                  }}
                  onDragOver={(event: DragEvent<HTMLDivElement>) => {
                    if (!canDrop(node)) return;
                    event.preventDefault();
                    event.dataTransfer.dropEffect = "move";
                    setOver(node.id);
                  }}
                  onDragLeave={() => setOver((now) => (now === node.id ? null : now))}
                  onDrop={(event: DragEvent<HTMLDivElement>) => {
                    event.preventDefault();
                    if (dragged && canDrop(node) && dragged.parentId !== node.id) onDrop(dragged.item, node.item);
                    endDrag();
                  }}
                  onDragEnd={endDrag}
                  onClick={() => onSelect(node.id)}
                  onKeyDown={(event: KeyboardEvent<HTMLDivElement>) => {
                    if (event.target !== event.currentTarget) return;
                    if (event.key === "Enter" || event.key === " ") {
                      event.preventDefault();
                      onSelect(node.id);
                    }
                  }}
                  className={cn(
                    "absolute cursor-pointer rounded-md border bg-layer-1 text-left outline-none focus-visible:ring-2 focus-visible:ring-accent-strong",
                    selected === node.id ? "border-accent-strong" : "border-subtle",
                    boxClass?.(node.item),
                    target && canDrop(node) && "border-dashed border-accent-strong",
                    target && !canDrop(node) && "opacity-40",
                    over === node.id && "bg-accent-subtle",
                    dragging === node.id && "opacity-50"
                  )}
                  style={{ left: at.x, top: at.y, width: W, height: H }}
                >
                  {box(node.item)}
                  {kids > 0 && (
                    <button
                      type="button"
                      aria-label={`${folded ? "Expand" : "Collapse"} the branch under ${name}`}
                      aria-expanded={!folded}
                      onClick={(event) => {
                        event.stopPropagation();
                        toggle(node.id);
                      }}
                      className="absolute -bottom-3 left-1/2 -translate-x-1/2 rounded-full border border-subtle bg-layer-1 px-2 text-body-xs-medium text-secondary hover:bg-layer-2-hover"
                    >
                      {folded ? `+ ${hiddenUnder(node.id)}` : "−"}
                    </button>
                  )}
                </div>
              );
            })}
          </div>
        </div>
        {side}
      </div>
    </div>
  );
}
