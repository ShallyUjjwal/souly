"use client";

import * as React from "react";
import type { DataModelGraph, GraphRelationshipEdge, GraphTableNode } from "@/lib/types";
import { KeyRound, Network } from "lucide-react";

/**
 * Interactive model graph (Phase 20): draggable table nodes, relationship
 * lines with cardinality, zoom/pan/fit. Pure SVG + pointer events — no new
 * diagramming dependency, consistent with the existing design system.
 *
 * Nodes start on a simple grid layout and persist their position in local
 * state as the user drags them. "Fit" restores the initial layout.
 */

const NODE_W = 190;
const NODE_ROW_H = 16;

interface NodePos {
  x: number;
  y: number;
}

function initialLayout(tables: GraphTableNode[]): Record<string, NodePos> {
  const perRow = Math.min(3, Math.max(1, Math.ceil(Math.sqrt(tables.length))));
  const pos: Record<string, NodePos> = {};
  tables.forEach((t, i) => {
    const col = i % perRow;
    const row = Math.floor(i / perRow);
    pos[t.dataset_id] = { x: 40 + col * (NODE_W + 60), y: 30 + row * 260 };
  });
  return pos;
}

function nodeHeight(table: GraphTableNode): number {
  return 52 + Math.min(table.columns.length, 8) * NODE_ROW_H;
}

export function ModelGraph({ graph }: { graph: DataModelGraph }) {
  const [positions, setPositions] = React.useState<Record<string, NodePos>>(() =>
    initialLayout(graph.tables),
  );
  const [zoom, setZoom] = React.useState(1);
  const [pan, setPan] = React.useState<NodePos>({ x: 0, y: 0 });
  const drag = React.useState<{ id: string | null; dx: number; dy: number } | null>(null)[0];
  const dragRef = React.useRef<{ id: string | null; dx: number; dy: number }>({
    id: null,
    dx: 0,
    dy: 0,
  });
  void drag;
  const panning = React.useRef<NodePos | null>(null);

  const byId = React.useMemo(
    () => new Map(graph.tables.map((t) => [t.dataset_id, t])),
    [graph.tables],
  );

  function startNodeDrag(e: React.PointerEvent, id: string) {
    const pos = positions[id] ?? { x: 0, y: 0 };
    dragRef.current = { id, dx: e.clientX - pos.x, dy: e.clientY - pos.y };
    (e.target as Element).setPointerCapture(e.pointerId);
  }

  function move(e: React.PointerEvent) {
    const d = dragRef.current;
    if (d.id) {
      const key = d.id;
      setPositions((prev) => ({
        ...prev,
        [key]: { x: e.clientX - d.dx, y: e.clientY - d.dy },
      }));
    } else if (panning.current) {
      setPan((prev) => ({
        x: prev.x + (e.clientX - panning.current!.x),
        y: prev.y + (e.clientY - panning.current!.y),
      }));
      panning.current = { x: e.clientX, y: e.clientY };
    }
  }

  function endDrag() {
    dragRef.current = { id: null, dx: 0, dy: 0 };
    panning.current = null;
  }

  function fit() {
    setPositions(initialLayout(graph.tables));
    setZoom(1);
    setPan({ x: 0, y: 0 });
  }

  function edgeLabel(rel: GraphRelationshipEdge): string {
    const card =
      rel.relationship_type === "many_to_one"
        ? "N : 1"
        : rel.relationship_type === "one_to_many"
          ? "1 : N"
          : rel.relationship_type === "one_to_one"
            ? "1 : 1"
            : "N : N";
    return card;
  }

  return (
    <div className="rounded-xl border border-border bg-surface">
      <div className="flex items-center justify-between px-4 py-3">
        <h2 className="flex items-center gap-2 text-sm font-semibold">
          <Network className="size-4" aria-hidden />
          Model graph
        </h2>
        <div className="flex items-center gap-1.5 text-sm">
          <button
            type="button"
            aria-label="Zoom out"
            className="rounded-md border border-border px-2 py-1 hover:bg-surface-muted"
            onClick={() => setZoom((z) => Math.max(0.4, z - 0.15))}
          >
            −
          </button>
          <button
            type="button"
            aria-label="Zoom in"
            className="rounded-md border border-border px-2 py-1 hover:bg-surface-muted"
            onClick={() => setZoom((z) => Math.min(2, z + 0.15))}
          >
            +
          </button>
          <button
            type="button"
            className="rounded-md border border-border px-2 py-1 hover:bg-surface-muted"
            onClick={fit}
          >
            Fit
          </button>
        </div>
      </div>
      <div
        className="h-96 cursor-grab overflow-hidden rounded-b-xl border-t border-border"
        onPointerMove={move}
        onPointerUp={endDrag}
        onPointerLeave={endDrag}
        onPointerDown={(e) => {
          panning.current = { x: e.clientX, y: e.clientY };
        }}
        data-testid="model-graph-canvas"
      >
        <svg
          role="img"
          aria-label={`Graph of ${graph.tables.length} tables and ${graph.relationships.length} relationships`}
          width="100%"
          height="100%"
        >
          <g transform={`translate(${pan.x}, ${pan.y}) scale(${zoom})`}>
            {graph.relationships
              .filter((r) => r.status !== "rejected")
              .map((rel) => {
                const a = positions[rel.source_dataset_id];
                const b = positions[rel.target_dataset_id];
                const ta = byId.get(rel.source_dataset_id);
                const tb = byId.get(rel.target_dataset_id);
                if (!a || !b || !ta || !tb) return null;
                const x1 = a.x + NODE_W / 2;
                const y1 = a.y + nodeHeight(ta) / 2;
                const x2 = b.x + NODE_W / 2;
                const y2 = b.y + nodeHeight(tb) / 2;
                return (
                  <g key={rel.relationship_id}>
                    <line
                      x1={x1}
                      y1={y1}
                      x2={x2}
                      y2={y2}
                      stroke="currentColor"
                      className="text-border"
                      strokeWidth={2}
                    />
                    <text
                      x={(x1 + x2) / 2}
                      y={(y1 + y2) / 2 - 6}
                      textAnchor="middle"
                      className="fill-muted-foreground text-[10px]"
                    >
                      {edgeLabel(rel)}
                    </text>
                  </g>
                );
              })}
            {graph.tables.map((t) => {
              const pos = positions[t.dataset_id] ?? { x: 0, y: 0 };
              return (
                <g
                  key={t.dataset_id}
                  transform={`translate(${pos.x}, ${pos.y})`}
                  onPointerDown={(e) => {
                    e.stopPropagation();
                    startNodeDrag(e, t.dataset_id);
                  }}
                  style={{ cursor: "grab" }}
                  data-testid={`graph-node-${t.table_name}`}
                >
                  <rect
                    width={NODE_W}
                    height={nodeHeight(t)}
                    rx={10}
                    className="fill-surface stroke-border"
                    strokeWidth={1.5}
                  />
                  <text x={12} y={20} className="fill-foreground text-[12px] font-semibold">
                    {t.name}
                  </text>
                  <text x={12} y={34} className="fill-muted-foreground text-[9px] uppercase">
                    {t.role ?? `${t.row_count} rows`}
                  </text>
                  {t.columns.slice(0, 8).map((c, i) => (
                    <g key={c.column_name}>
                      {c.column_name.endsWith("_id") ? (
                        <KeyRound
                          x={12}
                          y={46 + i * NODE_ROW_H - 9}
                          width={10}
                          height={10}
                          className="fill-amber-500"
                        />
                      ) : null}
                      <text
                        x={26}
                        y={46 + i * NODE_ROW_H + 1}
                        className="fill-muted-foreground text-[10px]"
                      >
                        {c.column_name}
                      </text>
                    </g>
                  ))}
                </g>
              );
            })}
          </g>
        </svg>
      </div>
      <p className="px-4 py-2 text-xs text-muted-foreground">
        Drag tables to arrange · scroll with the zoom buttons · keys mark identifier columns.
      </p>
    </div>
  );
}
