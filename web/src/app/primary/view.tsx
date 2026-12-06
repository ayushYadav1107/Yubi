"use client";

import { useState } from "react";
import {
  CartesianGrid, ComposedChart, Line, ReferenceLine, ResponsiveContainer, Scatter, Tooltip, XAxis, YAxis,
} from "recharts";

import { BondPicker } from "@/components/bond-picker";
import { axisProps, ChartPanel, DataTable, gridProps, Legend, series, type TipPayload, TooltipCard } from "@/components/charts";
import {
  Badge, Card, CardBody, CardHeader, ErrorNote, Field, Input, Segmented, Skeleton, Stat, StatGrid, Table, Td, Th,
} from "@/components/ui";
import { PageHeader } from "@/components/shell";
import { useDebounced, usePost } from "@/lib/api";
import { compact, num, pct } from "@/lib/format";
import { SAMPLE_DATE, useBonds } from "@/lib/market";
import type { BookBuildResponse, ElasticityResponse } from "@/lib/types";

type Rule = "YIELD_TIME" | "PRO_RATA";

function DemandChart({ bb, maxYield }: { bb: BookBuildResponse; maxYield: number | null }) {
  const target = bb.issue_size + bb.green_shoe;
  const data = bb.demand_curve;
  return (
    <ChartPanel
      height={280}
      legend={<span className="text-xs text-ink-2">Cumulative bids at or below each yield. Vertical: cut-off{maxYield !== null ? " and max yield" : ""}; horizontal: base + green shoe.</span>}
      chart={
        <ResponsiveContainer>
          <ComposedChart data={data} margin={{ top: 20, right: 16, bottom: 4, left: 0 }}>
            <CartesianGrid {...gridProps} />
            <XAxis dataKey="yield" type="number" domain={["dataMin", "dataMax"]} tickFormatter={(v) => `${(v * 100).toFixed(2)}%`} {...axisProps} />
            <YAxis {...axisProps} axisLine={false} width={44} />
            <Tooltip cursor={{ stroke: "var(--axis)" }} content={({ active, payload, label }) =>
              active && payload?.length ? (
                <TooltipCard title={`Yield ≤ ${pct(label as number, 3)}`}
                             rows={[{ name: "Cumulative demand", value: compact((payload as TipPayload)[0].value as number), color: series(1) }]} />
              ) : null} />
            <ReferenceLine y={target} stroke="var(--ink-2)" strokeDasharray="4 4"
                           label={{ value: `issue ${compact(target)}`, position: "insideTopLeft", fill: "var(--ink-2)", fontSize: 11 }} />
            {bb.cutoff_yield !== null && (
              <ReferenceLine x={bb.cutoff_yield} stroke={series(2)} strokeWidth={2}
                             label={{ value: `cut-off ${pct(bb.cutoff_yield, 2)}`, position: "top", fill: "var(--ink)", fontSize: 11 }} />
            )}
            {maxYield !== null && (
              <ReferenceLine x={maxYield} stroke="var(--critical)" strokeDasharray="4 4"
                             label={{ value: "max yield", position: "insideBottomRight", fill: "var(--ink-2)", fontSize: 11 }} />
            )}
            <Line type="stepAfter" dataKey="cumulative" stroke={series(1)} strokeWidth={2} dot={false} isAnimationActive={false}
                  activeDot={{ r: 4, strokeWidth: 2, stroke: "var(--surface)" }} />
          </ComposedChart>
        </ResponsiveContainer>
      }
      table={<DataTable columns={["Yield", "Cumulative demand"]} rows={data.map((d) => [pct(d.yield, 3), compact(d.cumulative)])} />}
    />
  );
}

function ElasticityChart({ el }: { el: ElasticityResponse }) {
  const { elasticity, intercept } = el.fit;
  const pts = el.points.map((p) => ({ price: p.price, quantity: p.quantity }));
  const prices = pts.map((p) => p.price);
  const lo = Math.min(...prices);
  const hi = Math.max(...prices);
  // Draw the fit only where it stays near the data (it explodes at the cheap end,
  // where the book is exhausted and observed demand is capped at the total bid).
  const cap = 1.5 * Math.max(...pts.map((p) => p.quantity));
  const fitted = elasticity !== null && intercept !== null
    ? Array.from({ length: 60 }, (_, i) => {
      const p = lo + ((hi - lo) * i) / 59;
      return { price: p, fit: Math.exp(intercept + elasticity * Math.log(p)) };
    }).filter((f) => f.fit <= cap)
    : [];
  return (
    <ChartPanel
      height={280}
      legend={<Legend items={[{ name: "Book: demand at or above price", color: series(1) }, { name: "Fitted ln Q = a + ε ln P", color: series(2) }]} />}
      chart={
        <ResponsiveContainer>
          <ComposedChart margin={{ top: 8, right: 16, bottom: 4, left: 0 }}>
            <CartesianGrid {...gridProps} />
            <XAxis dataKey="price" type="number" domain={["dataMin", "dataMax"]} tickFormatter={(v) => num(v, 2)} {...axisProps} />
            <YAxis type="number" {...axisProps} axisLine={false} width={44} />
            <Tooltip cursor={{ stroke: "var(--axis)" }} content={({ active, payload }) => {
              if (!active || !payload?.length) return null;
              const p = (payload as TipPayload)[0].payload as { price: number; quantity?: number; fit?: number };
              return <TooltipCard title={`Price ${num(p.price, 3)}`} rows={[
                ...(p.quantity !== undefined ? [{ name: "Demand", value: compact(p.quantity), color: series(1) }] : []),
                ...(p.fit !== undefined ? [{ name: "Fitted", value: compact(p.fit), color: series(2) }] : []),
              ]} />;
            }} />
            <Scatter data={pts} dataKey="quantity" fill={series(1)} isAnimationActive={false} />
            <Line data={fitted} dataKey="fit" stroke={series(2)} strokeWidth={2} dot={false} isAnimationActive={false} />
          </ComposedChart>
        </ResponsiveContainer>
      }
      table={<DataTable columns={["Price", "Demand"]} rows={pts.map((p) => [num(p.price, 3), compact(p.quantity)])} />}
    />
  );
}

export function PrimaryView() {
  const bonds = useBonds();
  const [size, setSize] = useState("400");
  const [shoe, setShoe] = useState("100");
  const [maxY, setMaxY] = useState("9.60");
  const [lot, setLot] = useState("1");
  const [rule, setRule] = useState<Rule>("YIELD_TIME");

  const n = (s: string) => (s.trim() === "" ? null : Number(s));
  const bbOk = (n(size) ?? 0) > 0 && (n(shoe) ?? 0) >= 0 && [n(maxY), n(lot)].every((v) => v === null || Number.isFinite(v));
  const bbBody = useDebounced(bbOk ? {
    issue_size: n(size), green_shoe: n(shoe) ?? 0, rule,
    max_yield: n(maxY) === null ? null : (n(maxY) as number) / 100,
    lot_size: n(lot) || null,
  } : null);
  const bb = usePost<BookBuildResponse>("/api/v1/bookbuild", bbBody);

  const [bondId, setBondId] = useState("NBFC-925-2029");
  const [sizes, setSizes] = useState("300, 500, 650");
  const sizeList = sizes.split(/[,\s]+/).filter(Boolean).map(Number);
  const elOk = sizeList.length > 0 && sizeList.length <= 25 && sizeList.every((v) => Number.isFinite(v) && v > 0);
  const elBody = useDebounced(elOk ? { bond_id: bondId, settlement: SAMPLE_DATE, sizes: sizeList, n_sims: 2000 } : null, 400);
  const el = usePost<ElasticityResponse>("/api/v1/elasticity", elBody);

  const d = bb.data;
  const filled = d?.allotments.filter((a) => a.allotted > 0).length ?? 0;

  return (
    <>
      <PageHeader
        title="Primary market"
        description="Run an electronic book-building auction on a bid book, then estimate how demand responds to price and what yield a new issue size would clear at."
      />

      <div className="grid gap-6 xl:grid-cols-3">
        <Card>
          <CardHeader title="Issue" subtitle="Sample order book: NBFC-925-2029, 60 bids (₹ crore)." />
          <CardBody className="flex flex-col gap-4">
            <div className="grid grid-cols-2 gap-3">
              <Field label="Base issue size"><Input inputMode="decimal" value={size} onChange={(e) => setSize(e.target.value)} /></Field>
              <Field label="Green shoe"><Input inputMode="decimal" value={shoe} onChange={(e) => setShoe(e.target.value)} /></Field>
              <Field label="Max yield (%)" hint="blank = no cap"><Input inputMode="decimal" value={maxY} onChange={(e) => setMaxY(e.target.value)} /></Field>
              <Field label="Lot size" hint="blank = no lots"><Input inputMode="decimal" value={lot} onChange={(e) => setLot(e.target.value)} /></Field>
            </div>
            <div className="flex flex-col gap-1.5">
              <span className="text-xs font-medium text-ink-2">Ties at the cut-off</span>
              <Segmented label="Allotment rule" value={rule} onChange={setRule}
                         options={[{ value: "YIELD_TIME", label: "Yield, then time" }, { value: "PRO_RATA", label: "Pro rata" }]} />
            </div>
            {d?.notes.map((note) => <p key={note} className="text-xs text-ink-2">• {note}</p>)}
          </CardBody>
        </Card>

        <Card className="xl:col-span-2">
          <CardHeader title="Auction result" subtitle="Uniform cut-off yield: every accepted bidder gets the same coupon." />
          <CardBody>
            {bb.error && <ErrorNote className="mb-4">{bb.error}</ErrorNote>}
            {!d ? <Skeleton className="h-80" /> : (
              <>
                <StatGrid className="mb-6">
                  <Stat label="Cut-off yield" value={pct(d.cutoff_yield, 4)} caption={d.fully_subscribed ? "fully subscribed" : "under-subscribed"} />
                  <Stat label="Allotted" value={compact(d.total_allotted)} caption={`of ${compact(d.issue_size + d.green_shoe)} offered`} />
                  <Stat label="Subscription" value={`${num(d.subscription, 2)}×`} caption={`${compact(d.total_bids)} bid in total`} />
                  <Stat label="Bidders filled" value={`${filled} / ${d.allotments.length}`} caption={`wtd. bid yield ${pct(d.weighted_avg_yield, 3)}`} />
                </StatGrid>
                <DemandChart bb={d} maxYield={bbBody?.max_yield ?? null} />
              </>
            )}
          </CardBody>
        </Card>
      </div>

      {d && (
        <Card className="mt-6">
          <CardHeader title="Allotments" subtitle="Ordered by yield, then arrival time; partially filled bids are at the cut-off." />
          <div className="max-h-96 overflow-auto">
            <Table>
              <thead className="sticky top-0 bg-surface">
                <tr><Th>Bidder</Th><Th align="right">Bid yield</Th><Th align="right">Time</Th><Th align="right">Bid</Th><Th align="right">Allotted</Th><Th>Fill</Th></tr>
              </thead>
              <tbody>
                {[...d.allotments].sort((a, b) => a.yield - b.yield || a.time - b.time).map((a) => {
                  const f = a.amount ? a.allotted / a.amount : 0;
                  return (
                    <tr key={`${a.bidder}-${a.time}`} className="hover:bg-surface-2/60">
                      <Td className="font-medium">{a.bidder}</Td>
                      <Td align="right">{pct(a.yield, 3)}</Td>
                      <Td align="right">{a.time}</Td>
                      <Td align="right">{num(a.amount, 0)}</Td>
                      <Td align="right">{num(a.allotted, 2)}</Td>
                      <Td>
                        <div className="flex items-center gap-2">
                          <div className="h-2 w-24 rounded-full bg-accent-wash" role="meter" aria-valuemin={0} aria-valuemax={100}
                               aria-valuenow={Math.round(f * 100)} aria-label={`${a.bidder} filled`}>
                            <div className="h-2 rounded-full bg-accent" style={{ width: `${f * 100}%` }} />
                          </div>
                          {f === 0 ? <Badge>rejected</Badge> : f < 1 ? <Badge tone="warning">partial</Badge> : null}
                        </div>
                      </Td>
                    </tr>
                  );
                })}
              </tbody>
            </Table>
          </div>
        </Card>
      )}

      <div className="mt-6 grid gap-6 xl:grid-cols-3">
        <Card>
          <CardHeader title="Demand elasticity" subtitle="Log-log fit of the book's demand on price, HC1 robust errors." />
          <CardBody className="flex flex-col gap-4">
            <BondPicker bonds={bonds.data} value={bondId} onChange={setBondId} label="Bond the book is for" />
            <Field label="Issue sizes to quote" hint="comma-separated, up to 25">
              <Input value={sizes} onChange={(e) => setSizes(e.target.value)} aria-invalid={!elOk} />
            </Field>
            {el.data && (
              <StatGrid className="grid-cols-2 sm:grid-cols-2 lg:grid-cols-2">
                <Stat label="Elasticity ε" value={num(el.data.fit.elasticity, 1)}
                      caption={`95% CI ${num(el.data.fit.ci95[0], 0)} … ${num(el.data.fit.ci95[1], 0)}`} />
                <Stat label="R²" value={num(el.data.fit.r2, 3)} caption={`n = ${el.data.fit.n} price levels`} />
              </StatGrid>
            )}
            {el.data && (
              <p className="text-xs leading-relaxed text-ink-2">
                Caveat: {el.data.caveat.replace(" - ", "; ")}.
              </p>
            )}
          </CardBody>
        </Card>
        <Card className="xl:col-span-2">
          <CardHeader title="Fitted demand curve" subtitle="Each dot: total bid amount at or above that price." />
          <CardBody>
            {el.error && <ErrorNote>{el.error}</ErrorNote>}
            {el.data ? <ElasticityChart el={el.data} /> : !el.error && <Skeleton className="h-72" />}
          </CardBody>
        </Card>
      </div>

      {el.data && (
        <Card className="mt-6">
          <CardHeader title="Clearing yields" subtitle="Price at which fitted demand equals the issue size; bands from 2,000 draws of the fitted parameters." />
          <Table>
            <thead>
              <tr><Th align="right">Issue size</Th><Th align="right">Clearing price</Th><Th align="right">Clearing yield</Th><Th align="right">95% band (yield)</Th></tr>
            </thead>
            <tbody>
              {el.data.clearing.map((c) => (
                <tr key={c.size}>
                  <Td align="right">{compact(c.size)}</Td>
                  <Td align="right">{num(c.price, 4)}</Td>
                  <Td align="right" className="font-medium">{pct(c.yield, 3)}</Td>
                  <Td align="right">{pct(c.yield_ci95[0], 3)} – {pct(c.yield_ci95[1], 3)}</Td>
                </tr>
              ))}
            </tbody>
          </Table>
        </Card>
      )}
    </>
  );
}
