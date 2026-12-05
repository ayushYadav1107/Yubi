"use client";

// Shared chart chrome so every chart follows the same marks/anatomy rules:
// recessive hairline grid, text-token axis labels, 2px lines, themed tooltip,
// an HTML legend for >= 2 series, and a table view for accessibility.
import { BarChart3, Table2 } from "lucide-react";
import { useState, type ReactNode } from "react";

import { niceBound } from "@/lib/format";
import { cn } from "./ui";

export const series = (i: number) => `var(--series-${i})`;

export const axisProps = {
  stroke: "var(--axis)",
  tick: { fill: "var(--ink-2)", fontSize: 11 },
  tickLine: false,
} as const;

export const gridProps = { stroke: "var(--grid)", strokeDasharray: "0", vertical: false } as const;

/**
 * Value label at the outer end of a horizontal bar (right of positive bars,
 * left of negative ones), so it never lands on the category labels.
 */
export function endLabel(format: (v: number) => string) {
  return function EndLabel(p: { x?: unknown; y?: unknown; width?: unknown; height?: unknown; value?: unknown }) {
    const [x, y, w, h, v] = [p.x, p.y, p.width, p.height, p.value].map(Number);
    const neg = v < 0;
    const end = neg ? Math.min(x, x + w) - 6 : Math.max(x, x + w) + 6;
    return (
      <text x={end} y={y + h / 2} dy="0.35em" textAnchor={neg ? "end" : "start"} fill="var(--ink-2)" fontSize={11}>
        {format(v)}
      </text>
    );
  };
}

/** Number-axis domain with headroom for end labels and clean tick values; always includes 0. */
export const paddedDomain: [(m: number) => number, (m: number) => number] = [
  (m) => Math.min(0, niceBound(m)),
  (m) => Math.max(0, niceBound(m)),
];

export interface TooltipRow {
  name: string;
  value: string;
  color?: string;
}

/** Tooltip shell; pages map Recharts' payload to rows with their own formatting. */
export function TooltipCard({ title, rows }: { title: ReactNode; rows: TooltipRow[] }) {
  return (
    <div className="min-w-40 rounded-lg border border-line bg-surface px-3 py-2 text-xs shadow-lg">
      <div className="mb-1 font-medium text-ink">{title}</div>
      {rows.map((r) => (
        <div key={r.name} className="flex items-center justify-between gap-4 py-0.5">
          <span className="flex items-center gap-1.5 text-ink-2">
            {r.color && <span className="inline-block size-2 rounded-full" style={{ background: r.color }} />}
            {r.name}
          </span>
          <span className="num font-medium text-ink">{r.value}</span>
        </div>
      ))}
    </div>
  );
}

/** Recharts passes `payload` items with name/value/color; this narrows the loose typing once. */
export type TipPayload = ReadonlyArray<{
  name?: string | number; value?: unknown; color?: string; dataKey?: unknown; payload?: Record<string, unknown>;
}>;

export function Legend({ items }: { items: { name: string; color: string; dashed?: boolean }[] }) {
  return (
    <ul className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-ink-2">
      {items.map((it) => (
        <li key={it.name} className="flex items-center gap-1.5">
          <svg width="16" height="8" aria-hidden>
            <line x1="1" y1="4" x2="15" y2="4" stroke={it.color} strokeWidth="2" strokeLinecap="round"
                  strokeDasharray={it.dashed ? "3 3" : undefined} />
          </svg>
          {it.name}
        </li>
      ))}
    </ul>
  );
}

/**
 * Chart with a built-in "table view" toggle: the same data as an accessible
 * table, so no value is gated behind hover or color.
 */
export function ChartPanel({ chart, table, legend, height = 260, className }: {
  chart: ReactNode; table: ReactNode; legend?: ReactNode; height?: number; className?: string;
}) {
  const [view, setView] = useState<"chart" | "table">("chart");
  return (
    <div className={cn("flex flex-col gap-3", className)}>
      <div className="flex min-h-6 items-center justify-between gap-3">
        <div className="min-w-0">{legend}</div>
        <button
          type="button"
          onClick={() => setView(view === "chart" ? "table" : "chart")}
          className="inline-flex shrink-0 cursor-pointer items-center gap-1 rounded-md px-1.5 py-1 text-[11px] text-ink-2 hover:bg-surface-2 hover:text-ink"
          aria-label={view === "chart" ? "Show data as a table" : "Show chart"}
        >
          {view === "chart" ? <Table2 className="size-3.5" /> : <BarChart3 className="size-3.5" />}
          {view === "chart" ? "Table" : "Chart"}
        </button>
      </div>
      {view === "chart" ? (
        <div style={{ height }} className="w-full min-w-0">{chart}</div>
      ) : (
        <div style={{ maxHeight: height + 40 }} className="overflow-auto rounded-lg border border-line">{table}</div>
      )}
    </div>
  );
}

/** Compact two-column-plus table used by ChartPanel table views. */
export function DataTable({ columns, rows }: { columns: string[]; rows: (string | number)[][] }) {
  return (
    <table className="w-full text-xs">
      <thead className="sticky top-0 bg-surface">
        <tr>
          {columns.map((c, i) => (
            <th key={c} scope="col" className={cn("border-b border-line px-3 py-1.5 font-medium text-ink-2", i ? "text-right" : "text-left")}>{c}</th>
          ))}
        </tr>
      </thead>
      <tbody>
        {rows.map((r, i) => (
          <tr key={i}>
            {r.map((v, j) => (
              <td key={j} className={cn("border-b border-line px-3 py-1 text-ink", j ? "num text-right" : "")}>{v}</td>
            ))}
          </tr>
        ))}
      </tbody>
    </table>
  );
}
