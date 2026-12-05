"use client";

import Link from "next/link";
import { Bar, BarChart, CartesianGrid, Cell, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

import {
  axisProps, ChartPanel, DataTable, endLabel, gridProps, Legend, paddedDomain, series, type TipPayload, TooltipCard,
} from "@/components/charts";
import {
  Badge, Card, CardBody, CardHeader, Empty, ErrorNote, PageHeader, Skeleton, Stat, StatGrid, Table, Td, Th,
} from "@/components/ui";
import { useGet, usePost } from "@/lib/api";
import { bp, day, num, pct } from "@/lib/format";
import { useBonds } from "@/lib/market";
import type { AnalyticsResponse, CurveResponse, QuoteIn } from "@/lib/types";

const CURVE_SERIES = [
  { key: "par", name: "Par yield", color: series(1) },
  { key: "zero", name: "Zero rate (cont.)", color: series(2) },
  { key: "forward_3m", name: "3M forward", color: series(3) },
] as const;

const BpLabel = endLabel((v) => `${Math.round(v)}`);

function CurveChart({ curve }: { curve: CurveResponse }) {
  const data = curve.sampled;
  return (
    <ChartPanel
      height={280}
      legend={<Legend items={CURVE_SERIES.map((s) => ({ name: s.name, color: s.color }))} />}
      chart={
        <ResponsiveContainer>
          <LineChart data={data} margin={{ top: 8, right: 12, bottom: 4, left: 0 }}>
            <CartesianGrid {...gridProps} />
            <XAxis dataKey="tenor" type="number" domain={[0, 30]} ticks={[0, 2, 5, 10, 15, 20, 30]}
                   tickFormatter={(t) => `${t}y`} {...axisProps} />
            <YAxis domain={["auto", "auto"]} tickFormatter={(v) => `${(v * 100).toFixed(1)}%`} width={48} {...axisProps} axisLine={false} />
            <Tooltip
              cursor={{ stroke: "var(--axis)" }}
              content={({ active, payload, label }) =>
                active && payload?.length ? (
                  <TooltipCard
                    title={`${label} years`}
                    rows={(payload as TipPayload).map((p) => ({ name: String(p.name), value: pct(p.value as number, 3), color: p.color }))}
                  />
                ) : null}
            />
            {CURVE_SERIES.map((s) => (
              <Line key={s.key} dataKey={s.key} name={s.name} stroke={s.color} strokeWidth={2} dot={false}
                    activeDot={{ r: 4, strokeWidth: 2, stroke: "var(--surface)" }} isAnimationActive={false} />
            ))}
          </LineChart>
        </ResponsiveContainer>
      }
      table={
        <DataTable
          columns={["Tenor", "Par", "Zero", "3M fwd", "DF"]}
          rows={data.filter((d) => Number.isInteger(d.tenor)).map((d) => [
            `${d.tenor}y`, pct(d.par, 3), pct(d.zero, 3), pct(d.forward_3m, 3), num(d.df, 5)])}
        />
      }
    />
  );
}

export function OverviewView() {
  const curve = useGet<CurveResponse>("/api/v1/curve");
  const samples = useGet<QuoteIn[]>("/api/v1/samples/quotes");
  const bonds = useBonds();
  // Price-quoted sample rows only: one row per bond, with yield-to-worst and spreads.
  const quotes = samples.data?.filter((q) => q.clean_price != null) ?? null;
  const book = usePost<AnalyticsResponse>("/api/v1/analytics", quotes ? { quotes } : null);

  const rows = book.data?.rows ?? [];
  const good = rows.filter((r) => r.error === null);
  const spreads = good
    .filter((r) => r.z_spread_bp !== null)
    .map((r) => ({ id: r.bond_id, z: r.z_spread_bp as number }))
    .sort((a, b) => b.z - a.z);
  const tenY = curve.data?.sampled.find((s) => s.tenor === 10);
  const error = curve.error ?? samples.error ?? book.error ?? bonds.error;

  return (
    <>
      <PageHeader
        title="Market overview"
        description="Reference curve, the sample bond book priced from market quotes, and spreads to the curve: all computed live by the pricing engine."
      />
      {error && <ErrorNote className="mb-6">{error}</ErrorNote>}

      <Card className="mb-6">
        <CardBody className="pt-5">
          <StatGrid>
            <Stat label="Bonds in registry" value={bonds.data?.length ?? "–"} caption="G-Sec, corporate, UST, Eurobond" />
            <Stat label="10Y par yield" value={pct(tenY?.par, 2)} caption={curve.data ? `${curve.data.name}` : "…"} />
            <Stat label="Curve as of" value={day(curve.data?.as_of)} caption={curve.data?.interpolation.replaceAll("_", " ").toLowerCase()} />
            <Stat
              label="Book priced in"
              value={book.serverMs !== null ? `${book.serverMs.toFixed(1)} ms` : "–"}
              caption={book.data ? `${book.data.summary.ok} quotes · spreads, KRDs, scenarios` : "…"}
            />
          </StatGrid>
        </CardBody>
      </Card>

      <div className="mb-6 grid gap-6 xl:grid-cols-5">
        <Card className="xl:col-span-3">
          <CardHeader title="Reference yield curve" subtitle="Bootstrapped from par yields; monotone-cubic zero interpolation." />
          <CardBody>{curve.data ? <CurveChart curve={curve.data} /> : <Skeleton className="h-72" />}</CardBody>
        </Card>

        <Card className="xl:col-span-2">
          <CardHeader title="Z-spread to the curve" subtitle="Parallel shift of the zero curve that reprices each bond's quote." />
          <CardBody>
            {!book.data ? <Skeleton className="h-72" /> : spreads.length === 0 ? <Empty>No spreads</Empty> : (
              <ChartPanel
                height={280}
                chart={
                  <ResponsiveContainer>
                    <BarChart data={spreads} layout="vertical" margin={{ top: 4, right: 16, bottom: 4, left: 8 }} barCategoryGap={6}>
                      <CartesianGrid {...gridProps} vertical horizontal={false} />
                      <XAxis type="number" {...axisProps} domain={paddedDomain} tickFormatter={(v) => `${Math.round(v)}`} />
                      <YAxis type="category" dataKey="id" width={132} {...axisProps} axisLine={false} />
                      <Tooltip
                        cursor={{ fill: "var(--surface-2)" }}
                        content={({ active, payload }) =>
                          active && payload?.length ? (
                            <TooltipCard title={String((payload as TipPayload)[0].payload?.id)}
                                         rows={[{ name: "Z-spread", value: bp((payload as TipPayload)[0].value as number), color: series(1) }]} />
                          ) : null}
                      />
                      <Bar dataKey="z" maxBarSize={18} radius={4} isAnimationActive={false} label={BpLabel}>
                        {spreads.map((s) => <Cell key={s.id} fill={s.z < 0 ? series(8) : series(1)} />)}
                      </Bar>
                    </BarChart>
                  </ResponsiveContainer>
                }
                table={<DataTable columns={["Bond", "Z-spread (bp)"]} rows={spreads.map((s) => [s.id, num(s.z, 1)])} />}
              />
            )}
          </CardBody>
        </Card>
      </div>

      <Card>
        <CardHeader
          title="Sample book"
          subtitle="Each quote is a clean price; the engine solves yield, yield-to-worst across call dates, and curve risk."
          action={<Link href="/batch" className="text-xs font-medium text-accent-ink hover:underline">Price your own →</Link>}
        />
        {!book.data ? <CardBody><Skeleton className="h-64" /></CardBody> : (
          <Table>
            <thead>
              <tr>
                <Th>Bond</Th><Th>Issuer</Th><Th>Rating</Th>
                <Th align="right">Clean</Th><Th align="right">Yield</Th><Th align="right">Yield to worst</Th>
                <Th align="right">Z-spread</Th><Th align="right">Mod. dur.</Th><Th align="right">DV01</Th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r, i) => {
                const meta = bonds.byId.get(r.bond_id)?.meta;
                return (
                  <tr key={i} className="hover:bg-surface-2/60">
                    <Td className="font-medium">{r.bond_id}</Td>
                    <Td className="text-ink-2">{meta?.issuer ?? "–"}</Td>
                    <Td>{meta?.rating ? <Badge>{meta.rating}</Badge> : "–"}</Td>
                    {r.error ? (
                      <Td colSpan={6} className="text-ink-2"><Badge tone="critical">error</Badge> <span className="ml-2 text-xs">{r.error}</span></Td>
                    ) : (
                      <>
                        <Td align="right">{num(r.clean, 3)}</Td>
                        <Td align="right">{pct(r.yield, 3)}</Td>
                        <Td align="right">
                          {r.workout_kind === "CALL" && (
                            <Badge tone="accent" className="mr-2" title={`Worst case: called on ${day(r.workout_date)}`}>to call</Badge>
                          )}
                          {pct(r.yield_to_worst, 3)}
                        </Td>
                        <Td align="right">{bp(r.z_spread_bp)}</Td>
                        <Td align="right">{num(r.modified, 2)}</Td>
                        <Td align="right">{num(r.dv01, 4)}</Td>
                      </>
                    )}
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
