"use client";

import {
  ArrowRight, BarChart3, CalendarDays, ChartSpline, Fingerprint, Landmark, Library, Percent, ShieldCheck, Sparkles,
  TableProperties, Timer, Zap, type LucideIcon,
} from "lucide-react";
import Link from "next/link";
import type { ReactNode } from "react";
import { Bar, BarChart, CartesianGrid, Cell, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

import {
  axisProps, ChartPanel, DataTable, endLabel, gridProps, Legend, paddedDomain, series, type TipPayload, TooltipCard,
} from "@/components/charts";
import { CountUp } from "@/components/motion";
import { Badge, Card, CardBody, CardHeader, Empty, ErrorNote, Skeleton, Table, Td, Th } from "@/components/ui";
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

function HeroTile({ icon: Icon, label, value, caption }: {
  icon: LucideIcon; label: string; value: ReactNode; caption: ReactNode;
}) {
  return (
    <div className="rounded-2xl border border-white/10 bg-white/[0.06] p-4 backdrop-blur-md transition-colors hover:bg-white/[0.09]">
      <div className="flex items-center gap-2 text-[11px] font-medium tracking-wide text-white/60 uppercase">
        <Icon className="size-3.5 text-[#a5b4fc]" aria-hidden />{label}
      </div>
      <div className="mt-2 truncate text-2xl font-semibold tracking-tight">{value}</div>
      <div className="mt-1 truncate text-[11px] text-white/50">{caption}</div>
    </div>
  );
}

/** The zero curve as a decorative line along the bottom of the hero, drawn in on load. */
function HeroCurve({ curve }: { curve: CurveResponse }) {
  const pts = curve.sampled;
  const zs = pts.map((p) => p.zero);
  const lo = Math.min(...zs), hi = Math.max(...zs);
  const d = pts
    .map((p, i) => `${i ? "L" : "M"}${((p.tenor / 30) * 1000).toFixed(1)},${(190 - ((p.zero - lo) / (hi - lo || 1)) * 150).toFixed(1)}`)
    .join(" ");
  return (
    <svg viewBox="0 0 1000 200" preserveAspectRatio="none" className="pointer-events-none absolute inset-x-0 bottom-0 h-1/2 w-full opacity-60" aria-hidden>
      <defs>
        <linearGradient id="hero-stroke" x1="0" x2="1">
          <stop offset="0" stopColor="#6366f1" stopOpacity="0" />
          <stop offset=".3" stopColor="#818cf8" />
          <stop offset=".7" stopColor="#c084fc" />
          <stop offset="1" stopColor="#22d3ee" />
        </linearGradient>
        <linearGradient id="hero-fill" x1="0" x2="0" y1="0" y2="1">
          <stop offset="0" stopColor="#818cf8" stopOpacity=".22" />
          <stop offset="1" stopColor="#818cf8" stopOpacity="0" />
        </linearGradient>
      </defs>
      <path d={`${d} L1000,200 L0,200 Z`} fill="url(#hero-fill)" />
      <path d={d} fill="none" stroke="url(#hero-stroke)" strokeWidth="2.5" vectorEffect="non-scaling-stroke"
            pathLength={1} strokeDasharray="1" style={{ animation: "draw 1.8s cubic-bezier(.2,.7,.2,1) both" }} />
    </svg>
  );
}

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
                    activeDot={{ r: 4, strokeWidth: 2, stroke: "var(--surface)" }} animationDuration={900} />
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
      <section className="relative mb-6 overflow-hidden rounded-3xl border border-white/10 bg-rail text-white shadow-card">
        {/* aurora blobs + the live zero curve drawn across the background */}
        <div className="drift pointer-events-none absolute -top-40 -right-24 size-[30rem] rounded-full bg-[#6366f1]/45 blur-3xl" aria-hidden />
        <div className="drift pointer-events-none absolute -bottom-48 left-1/4 size-[26rem] rounded-full bg-[#06b6d4]/25 blur-3xl" style={{ animationDelay: "-7s" }} aria-hidden />
        <div className="drift pointer-events-none absolute top-10 -left-24 size-72 rounded-full bg-[#a855f7]/25 blur-3xl" style={{ animationDelay: "-3s" }} aria-hidden />
        {curve.data && <HeroCurve curve={curve.data} />}

        <div className="relative grid gap-8 p-7 sm:p-10 xl:grid-cols-5">
          <div className="xl:col-span-3">
            <div className="inline-flex items-center gap-2 rounded-full border border-white/15 bg-white/[0.06] px-3 py-1 text-xs text-white/80 backdrop-blur">
              <Sparkles className="size-3.5 text-[#a5b4fc]" aria-hidden />
              Problem 1 · High-precision bond pricing
            </div>
            <h1 className="mt-5 text-4xl leading-[1.1] font-semibold tracking-tight sm:text-5xl">
              Every price,<br /><span className="text-brand">proven to the last digit.</span>
            </h1>
            <p className="mt-4 max-w-xl text-sm leading-relaxed text-white/70 sm:text-base">
              A vectorised engine for Indian and international bonds: yields, risk, curve spreads and
              primary-market demand, each checked against an independent 50-digit reference.
            </p>
            <ul className="mt-6 flex flex-wrap gap-2 text-xs text-white/80">
              {[
                { icon: ShieldCheck, text: "50-digit oracle parity" },
                { icon: Fingerprint, text: "Bit-identical batches" },
                { icon: Landmark, text: "SEBI · ICMA · ISDA conventions" },
              ].map(({ icon: Icon, text }) => (
                <li key={text} className="inline-flex items-center gap-1.5 rounded-full border border-white/10 bg-white/[0.05] px-3 py-1.5">
                  <Icon className="size-3.5 text-[#67e8f9]" aria-hidden />{text}
                </li>
              ))}
            </ul>
            <div className="mt-8 flex flex-wrap gap-3">
              <Link href="/pricer" className="group inline-flex h-10 items-center gap-2 rounded-xl bg-white px-4 text-sm font-medium text-[#14151f] shadow-lg transition-transform hover:-translate-y-0.5">
                Open the pricer <ArrowRight className="size-4 transition-transform group-hover:translate-x-0.5" aria-hidden />
              </Link>
              <Link href="/performance" className="inline-flex h-10 items-center gap-2 rounded-xl border border-white/15 bg-white/[0.06] px-4 text-sm font-medium text-white backdrop-blur transition-colors hover:bg-white/[0.12]">
                <Zap className="size-4 text-[#fde68a]" aria-hidden /> Run a benchmark
              </Link>
            </div>
          </div>

          <div className="grid grid-cols-2 gap-3 self-end xl:col-span-2">
            <HeroTile icon={Library} label="Bonds in registry" caption="G-Sec, corporate, UST, Eurobond"
                      value={<CountUp value={bonds.data?.length} format={(v) => v.toFixed(0)} />} />
            <HeroTile icon={Percent} label="10Y par yield" caption={curve.data?.name ?? "…"}
                      value={<CountUp value={tenY?.par} format={(v) => pct(v, 2)} />} />
            <HeroTile icon={Timer} label="Book priced in"
                      caption={book.data ? `${book.data.summary.ok} quotes · spreads, KRDs, scenarios` : "…"}
                      value={<><CountUp value={book.serverMs} format={(v) => v.toFixed(1)} /><span className="ml-1 text-sm text-white/60">ms</span></>} />
            <HeroTile icon={CalendarDays} label="Curve as of" caption={curve.data?.interpolation.replaceAll("_", " ").toLowerCase() ?? "…"}
                      value={day(curve.data?.as_of)} />
          </div>
        </div>
      </section>
      {error && <ErrorNote className="mb-6">{error}</ErrorNote>}

      <div className="mb-6 grid gap-6 xl:grid-cols-5">
        <Card className="xl:col-span-3">
          <CardHeader icon={ChartSpline} title="Reference yield curve" subtitle="Bootstrapped from par yields; monotone-cubic interpolation." />
          <CardBody>{curve.data ? <CurveChart curve={curve.data} /> : <Skeleton className="h-72" />}</CardBody>
        </Card>

        <Card className="xl:col-span-2">
          <CardHeader icon={BarChart3} title="Z-spread to the curve" subtitle="Parallel shift of the zero curve that reprices each bond's quote." />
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
                      <Bar dataKey="z" maxBarSize={18} radius={4} animationDuration={900} label={BpLabel}>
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
          icon={TableProperties}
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
