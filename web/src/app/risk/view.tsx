"use client";

import { useState } from "react";
import { Bar, BarChart, CartesianGrid, Cell, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

import {
  axisProps, ChartPanel, DataTable, endLabel, gridProps, paddedDomain, series, type TipPayload, TooltipCard,
} from "@/components/charts";
import {
  Badge, Card, CardBody, CardHeader, cn, ErrorNote, Skeleton, Stat, StatGrid, Table, Td, Th,
} from "@/components/ui";
import { PageHeader } from "@/components/shell";
import { useGet, usePost } from "@/lib/api";
import { bp, num, pct, signed } from "@/lib/format";
import type { AnalyticsResponse, AnalyticsRow, QuoteIn } from "@/lib/types";

function KrdChart({ row }: { row: AnalyticsRow }) {
  const data = Object.entries(row.key_rate_durations ?? {}).map(([k, v]) => ({ key: k, krd: v ?? 0 }));
  const total = data.reduce((a, d) => a + d.krd, 0);
  return (
    <ChartPanel
      height={230}
      legend={<span className="text-xs text-ink-2">Sum {num(total, 4)} = effective duration {num(row.effective_duration, 4)}</span>}
      chart={
        <ResponsiveContainer>
          <BarChart data={data} margin={{ top: 16, right: 8, bottom: 4, left: 0 }}>
            <CartesianGrid {...gridProps} />
            <XAxis dataKey="key" {...axisProps} />
            <YAxis {...axisProps} axisLine={false} width={40} tickFormatter={(v) => num(v, 1)} />
            <Tooltip cursor={{ fill: "var(--surface-2)" }} content={({ active, payload, label }) =>
              active && payload?.length ? (
                <TooltipCard title={`Key rate ${label}`} rows={[{ name: "Duration", value: num((payload as TipPayload)[0].value as number, 4), color: series(1) }]} />
              ) : null} />
            <Bar dataKey="krd" fill={series(1)} maxBarSize={24} radius={[4, 4, 0, 0]} isAnimationActive={false} />
          </BarChart>
        </ResponsiveContainer>
      }
      table={<DataTable columns={["Key rate", "Duration"]} rows={data.map((d) => [d.key, num(d.krd, 4)])} />}
    />
  );
}

const PnlLabel = endLabel((v) => signed(v, 2));

function ScenarioChart({ row }: { row: AnalyticsRow }) {
  const data = Object.entries(row.scenario_pnl ?? {}).map(([name, v]) => ({ name, pnl: v ?? 0 }));
  return (
    <ChartPanel
      height={300}
      legend={<span className="text-xs text-ink-2">Dirty-price change per 100 face; Z-spread held fixed. Blue gains, red losses.</span>}
      chart={
        <ResponsiveContainer>
          <BarChart data={data} layout="vertical" margin={{ top: 4, right: 16, bottom: 4, left: 8 }} barCategoryGap={5}>
            <CartesianGrid {...gridProps} vertical horizontal={false} />
            <XAxis type="number" {...axisProps} tickFormatter={(v) => num(v, 1)}
                   domain={paddedDomain} />
            <YAxis type="category" dataKey="name" width={210} {...axisProps} axisLine={false} />
            <ReferenceLine x={0} stroke="var(--axis)" />
            <Tooltip cursor={{ fill: "var(--surface-2)" }} content={({ active, payload }) =>
              active && payload?.length ? (
                <TooltipCard title={String((payload as TipPayload)[0].payload?.name)}
                             rows={[{ name: "P&L per 100", value: signed((payload as TipPayload)[0].value as number, 4) }]} />
              ) : null} />
            <Bar dataKey="pnl" maxBarSize={16} radius={4} isAnimationActive={false} label={PnlLabel}>
              {data.map((d) => <Cell key={d.name} fill={d.pnl < 0 ? series(8) : series(1)} />)}
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      }
      table={<DataTable columns={["Scenario", "P&L per 100"]} rows={data.map((d) => [d.name, signed(d.pnl, 4)])} />}
    />
  );
}

export function RiskView() {
  const samples = useGet<QuoteIn[]>("/api/v1/samples/quotes");
  const quotes = samples.data?.filter((q) => q.clean_price != null) ?? null;
  const book = usePost<AnalyticsResponse>("/api/v1/analytics", quotes ? { quotes } : null);
  const rows = (book.data?.rows ?? []).filter((r) => r.error === null);
  const [picked, setPicked] = useState<string | null>(null);
  const row = rows.find((r) => r.bond_id === picked) ?? rows[0];

  return (
    <>
      <PageHeader
        title="Risk & spreads"
        description={<>Spreads and curve risk of the sample book against the reference curve: Z-spread, G-spread, effective duration and convexity, key-rate durations and scenario P&amp;L. Every derivative is analytic, so the key-rate durations add up exactly to the effective duration.</>}
      />
      {(samples.error || book.error) && <ErrorNote className="mb-6">{samples.error ?? book.error}</ErrorNote>}

      <Card className="mb-6">
        <CardHeader title={`Book vs ${book.data?.curve ?? "reference curve"}`} subtitle="Select a row to see its key-rate profile and scenarios." />
        {!book.data ? <CardBody><Skeleton className="h-64" /></CardBody> : (
          <Table>
            <thead>
              <tr>
                <Th>Bond</Th><Th align="right">Clean</Th><Th align="right">Yield</Th><Th align="right">Z-spread</Th>
                <Th align="right">G-spread</Th><Th align="right">Eff. duration</Th><Th align="right">Eff. convexity</Th>
                <Th align="right">PV01</Th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr
                  key={r.bond_id}
                  onClick={() => setPicked(r.bond_id)}
                  onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && setPicked(r.bond_id)}
                  tabIndex={0}
                  aria-selected={row?.bond_id === r.bond_id}
                  className={cn("cursor-pointer outline-none focus-visible:bg-surface-2",
                    row?.bond_id === r.bond_id ? "bg-accent-wash" : "hover:bg-surface-2/60")}
                >
                  <Td className="font-medium">{r.bond_id}</Td>
                  <Td align="right">{num(r.clean, 3)}</Td>
                  <Td align="right">{pct(r.yield, 3)}</Td>
                  <Td align="right">{bp(r.z_spread_bp)}</Td>
                  <Td align="right">{bp(r.g_spread_bp)}</Td>
                  <Td align="right">{num(r.effective_duration, 3)}</Td>
                  <Td align="right">{num(r.effective_convexity, 2)}</Td>
                  <Td align="right">{num(r.pv01, 4)}</Td>
                </tr>
              ))}
            </tbody>
          </Table>
        )}
      </Card>

      {row && (
        <>
          <Card className="mb-6">
            <CardBody className="pt-5">
              <StatGrid>
                <Stat label="Selected" value={row.bond_id} caption={row.workout_kind === "CALL" ? <Badge tone="accent">callable</Badge> : undefined} />
                <Stat label="Z-spread" value={bp(row.z_spread_bp)} caption="over the zero curve" />
                <Stat label="G-spread" value={bp(row.g_spread_bp)} caption="over the interpolated par yield" />
                <Stat label="PV01" value={num(row.pv01, 5)} caption="per 100 face, +1 bp parallel" />
              </StatGrid>
            </CardBody>
          </Card>
          <div className="grid gap-6 xl:grid-cols-2">
            <Card>
              <CardHeader title="Key-rate durations" subtitle="Sensitivity to a 1 bp move at each key tenor (triangular bumps)." />
              <CardBody><KrdChart row={row} /></CardBody>
            </Card>
            <Card>
              <CardHeader title="Scenario P&L" subtitle="Parallel shifts, steepeners, flatteners and a twist on the zero curve." />
              <CardBody><ScenarioChart row={row} /></CardBody>
            </Card>
          </div>
        </>
      )}
    </>
  );
}
