"use client";

import { Minus, Plus, RotateCcw, Trash2 } from "lucide-react";
import { useMemo, useState } from "react";
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

import { axisProps, ChartPanel, DataTable, gridProps, Legend, series, type TipPayload, TooltipCard } from "@/components/charts";
import {
  Button, Card, CardBody, CardHeader, ErrorNote, Field, Input, Select, Skeleton, Table, Td, Th,
} from "@/components/ui";
import { PageHeader } from "@/components/shell";
import { useDebounced, useGet, usePost } from "@/lib/api";
import { bp, pct } from "@/lib/format";
import type { AnalyticsResponse, CurveIn, CurveResponse, Meta, QuoteIn } from "@/lib/types";

const PILLARS = [0.25, 0.5, 1, 2, 3, 5, 7, 10, 15, 20, 30];
const tenorLabel = (t: number) => (t < 1 ? `${Math.round(t * 12)}M` : `${t}Y`);

interface Row { tenor: string; rate: string }

function Comparison({ base, custom, field, title }: {
  base: CurveResponse; custom: CurveResponse | null; field: "zero" | "forward_3m"; title: string;
}) {
  const data = base.sampled.map((s, i) => ({ tenor: s.tenor, base: s[field], custom: custom?.sampled[i]?.[field] ?? null }));
  const items = [{ name: "Reference", color: series(1) }, ...(custom ? [{ name: "Custom", color: series(2) }] : [])];
  return (
    <ChartPanel
      height={250}
      legend={<Legend items={items} />}
      chart={
        <ResponsiveContainer>
          <LineChart data={data} margin={{ top: 8, right: 12, bottom: 4, left: 0 }}>
            <CartesianGrid {...gridProps} />
            <XAxis dataKey="tenor" type="number" domain={[0, 30]} ticks={[0, 2, 5, 10, 15, 20, 30]} tickFormatter={(t) => `${t}y`} {...axisProps} />
            <YAxis domain={["auto", "auto"]} tickFormatter={(v) => `${(v * 100).toFixed(1)}%`} width={48} {...axisProps} axisLine={false} />
            <Tooltip cursor={{ stroke: "var(--axis)" }} content={({ active, payload, label }) =>
              active && payload?.length ? (
                <TooltipCard title={`${title} · ${label}y`} rows={(payload as TipPayload).map((p) => ({
                  name: String(p.name), value: pct(p.value as number, 3), color: p.color }))} />
              ) : null} />
            <Line dataKey="base" name="Reference" stroke={series(1)} strokeWidth={2} dot={false} isAnimationActive={false}
                  activeDot={{ r: 4, strokeWidth: 2, stroke: "var(--surface)" }} />
            {custom && (
              <Line dataKey="custom" name="Custom" stroke={series(2)} strokeWidth={2} dot={false} isAnimationActive={false}
                    activeDot={{ r: 4, strokeWidth: 2, stroke: "var(--surface)" }} />
            )}
          </LineChart>
        </ResponsiveContainer>
      }
      table={<DataTable columns={["Tenor", "Reference", "Custom"]}
                        rows={data.filter((d) => Number.isInteger(d.tenor)).map((d) => [`${d.tenor}y`, pct(d.base, 3), pct(d.custom, 3)])} />}
    />
  );
}

export function CurveView() {
  const ref = useGet<CurveResponse>("/api/v1/curve");
  const meta = useGet<Meta>("/api/v1/meta");
  const samples = useGet<QuoteIn[]>("/api/v1/samples/quotes");
  const [rows, setRows] = useState<Row[] | null>(null);
  const [interp, setInterp] = useState("MONOTONE_CUBIC");

  // Start from the quotes the reference curve was built from, so an untouched editor rebuilds
  // the same curve. (Sampled par below one coupon period is a coupon-bond rate, not the bill quote.)
  const initial = useMemo<Row[] | null>(() => {
    if (!ref.data) return null;
    const src = ref.data.source;
    if (src?.type === "par") return src.points.map((p) => ({ tenor: String(p.tenor), rate: (p.rate * 100).toFixed(3) }));
    const par = new Map(ref.data.sampled.map((s) => [s.tenor, s.par]));
    return PILLARS.map((t) => ({ tenor: tenorLabel(t), rate: ((par.get(t) ?? 0) * 100).toFixed(3) }));
  }, [ref.data]);
  const table = rows ?? initial ?? [];

  const valid = table.length > 0 && table.every((r) => r.tenor.trim() && Number.isFinite(Number(r.rate)) && r.rate.trim() !== "");
  const curveIn: CurveIn | null = valid
    ? { name: "custom", type: "par", frequency: 2, interpolation: interp,
        points: table.map((r) => ({ tenor: r.tenor.trim().toUpperCase(), rate: Number(r.rate) / 100 })) }
    : null;
  const debounced = useDebounced(curveIn, 350);
  const custom = usePost<CurveResponse>("/api/v1/curve", debounced);

  const quotes = samples.data?.filter((q) => q.clean_price != null) ?? null;
  const onRef = usePost<AnalyticsResponse>("/api/v1/analytics", quotes ? { quotes } : null);
  const onCustom = usePost<AnalyticsResponse>("/api/v1/analytics", quotes && debounced && !custom.error ? { quotes, curve: debounced } : null);

  const edit = (i: number, patch: Partial<Row>) => setRows(table.map((r, j) => (j === i ? { ...r, ...patch } : r)));
  const shift = (bps: number) => setRows(table.map((r) => ({ ...r, rate: (Number(r.rate) + bps / 100).toFixed(3) })));

  return (
    <>
      <PageHeader
        title="Yield curve"
        description="Edit the par curve and pick an interpolator. The server bootstraps zero rates so every pillar par bond reprices to exactly 100, then reprices the sample book on your curve."
      />
      {(ref.error || custom.error) && <ErrorNote className="mb-6">{ref.error ?? custom.error}</ErrorNote>}

      <div className="grid gap-6 xl:grid-cols-3">
        <Card>
          <CardHeader title="Par curve" subtitle="Semi-annual par yields (%). Tenors like 3M, 2Y, 18M." />
          <CardBody className="flex flex-col gap-4">
            <Field label="Interpolation" hint="Monotone cubic avoids overshoot; log-linear DF gives flat forwards; linear zero is the simplest.">
              <Select value={interp} onChange={(e) => setInterp(e.target.value)}>
                {(meta.data?.interpolations ?? ["MONOTONE_CUBIC"]).map((m) => (
                  <option key={m} value={m}>{m.replaceAll("_", " ").toLowerCase()}</option>
                ))}
              </Select>
            </Field>
            {!initial ? <Skeleton className="h-80" /> : (
              <div className="max-h-96 overflow-auto rounded-lg border border-line">
                <table className="w-full text-sm">
                  <thead className="sticky top-0 bg-surface">
                    <tr>
                      <th scope="col" className="border-b border-line px-3 py-1.5 text-left text-xs font-medium text-ink-2">Tenor</th>
                      <th scope="col" className="border-b border-line px-3 py-1.5 text-left text-xs font-medium text-ink-2">Par %</th>
                      <th scope="col" className="border-b border-line" aria-label="Actions" />
                    </tr>
                  </thead>
                  <tbody>
                    {table.map((r, i) => (
                      <tr key={i}>
                        <td className="border-b border-line px-2 py-1">
                          <Input aria-label={`Tenor ${i + 1}`} className="h-8" value={r.tenor} onChange={(e) => edit(i, { tenor: e.target.value })} />
                        </td>
                        <td className="border-b border-line px-2 py-1">
                          <Input aria-label={`Par yield ${i + 1}`} className="h-8" inputMode="decimal" value={r.rate}
                                 onChange={(e) => edit(i, { rate: e.target.value })} />
                        </td>
                        <td className="border-b border-line px-1 py-1 text-right">
                          <Button variant="ghost" size="icon" aria-label={`Remove ${r.tenor}`} disabled={table.length <= 1}
                                  onClick={() => setRows(table.filter((_, j) => j !== i))}>
                            <Trash2 className="size-3.5" />
                          </Button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            <div className="flex flex-wrap gap-2">
              <Button variant="secondary" size="sm" onClick={() => shift(-25)} aria-label="Shift curve down 25 bp">
                <Minus className="size-3.5" aria-hidden /> 25bp
              </Button>
              <Button variant="secondary" size="sm" onClick={() => shift(25)} aria-label="Shift curve up 25 bp">
                <Plus className="size-3.5" aria-hidden /> 25bp
              </Button>
              <Button variant="secondary" size="sm" onClick={() => setRows([...table, { tenor: "", rate: "" }])}>Add pillar</Button>
              <Button variant="ghost" size="sm" onClick={() => { setRows(null); setInterp("MONOTONE_CUBIC"); }}>
                <RotateCcw className="size-3.5" /> Reset
              </Button>
            </div>
          </CardBody>
        </Card>

        <div className="flex flex-col gap-6 xl:col-span-2">
          <Card>
            <CardHeader title="Zero rates" subtitle="Continuously compounded, ACT/365F." />
            <CardBody>{ref.data ? <Comparison base={ref.data} custom={custom.data} field="zero" title="Zero" /> : <Skeleton className="h-64" />}</CardBody>
          </Card>
          <Card>
            <CardHeader title="3-month forward rates" subtitle="Forwards magnify interpolation artefacts: compare the interpolators here." />
            <CardBody>{ref.data ? <Comparison base={ref.data} custom={custom.data} field="forward_3m" title="3M forward" /> : <Skeleton className="h-64" />}</CardBody>
          </Card>
        </div>
      </div>

      <Card className="mt-6">
        <CardHeader title="Sample book on your curve" subtitle="Same market prices, different curve: the Z-spread absorbs the difference." />
        {!onRef.data ? <CardBody><Skeleton className="h-48" /></CardBody> : (
          <Table>
            <thead>
              <tr>
                <Th>Bond</Th><Th align="right">Yield</Th><Th align="right">Z-spread (reference)</Th>
                <Th align="right">Z-spread (custom)</Th><Th align="right">Change</Th><Th align="right">Eff. duration (custom)</Th>
              </tr>
            </thead>
            <tbody>
              {onRef.data.rows.filter((r) => !r.error).map((r) => {
                const c = onCustom.data?.rows.find((x) => x.bond_id === r.bond_id);
                const d = c?.z_spread_bp != null && r.z_spread_bp != null ? c.z_spread_bp - r.z_spread_bp : null;
                return (
                  <tr key={r.bond_id} className={onCustom.loading ? "opacity-60" : ""}>
                    <Td className="font-medium">{r.bond_id}</Td>
                    <Td align="right">{pct(r.yield, 3)}</Td>
                    <Td align="right">{bp(r.z_spread_bp)}</Td>
                    <Td align="right">{bp(c?.z_spread_bp)}</Td>
                    <Td align="right">{bp(d)}</Td>
                    <Td align="right">{c?.effective_duration?.toFixed(3) ?? "–"}</Td>
                  </tr>
                );
              })}
            </tbody>
          </Table>
        )}
      </Card>
    </>
  );
}
