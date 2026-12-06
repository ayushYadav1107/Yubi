"use client";

import { useState } from "react";
import {
  CartesianGrid, Line, LineChart, ReferenceDot, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";

import { BondPicker } from "@/components/bond-picker";
import { axisProps, ChartPanel, DataTable, gridProps, series, type TipPayload, TooltipCard } from "@/components/charts";
import { ScheduleChart } from "@/components/schedule-chart";
import {
  Badge, Card, CardBody, CardHeader, ErrorNote, Field, Input, Segmented, Skeleton, Stat, StatGrid,
} from "@/components/ui";
import { PageHeader } from "@/components/shell";
import { useDebounced, useGet, usePost } from "@/lib/api";
import { day, num, pct } from "@/lib/format";
import { features, SAMPLE_DATE, useBonds } from "@/lib/market";
import type { PriceResponse, ProfileResponse, ScheduleResponse, TermSheet } from "@/lib/types";

type Mode = "price" | "yield";

function TermSheetSummary({ b }: { b: TermSheet }) {
  const rows: [string, string][] = [
    ["Coupon", `${pct(b.coupon_rate, 2)} ${b.frequency ? `· ${b.frequency}×/yr` : "· zero"}`],
    ["Issue → maturity", `${day(b.issue_date)} → ${day(b.maturity_date)}`],
    ["Day count", b.day_count],
    ["Calendar / roll", `${b.calendar} · ${b.payment_roll.toLowerCase()}`],
    ["Yield convention", b.yield_convention === "SEBI_XIRR" ? "SEBI XIRR (annual, ACT/365)" : `Street, ${b.compounding ?? b.frequency ?? 1}×/yr`],
    ["Settlement / record", `T+${b.settlement_days} · ex ${b.record_days}d`],
  ];
  return (
    <dl className="grid grid-cols-1 gap-x-6 gap-y-2 text-sm sm:grid-cols-2">
      {rows.map(([k, v]) => (
        <div key={k} className="flex justify-between gap-3 border-b border-line pb-1.5">
          <dt className="text-ink-2">{k}</dt>
          <dd className="num text-right text-ink">{v}</dd>
        </div>
      ))}
    </dl>
  );
}

function ProfileCharts({ profile, at }: { profile: ProfileResponse; at: { y: number; clean: number; mod: number } | null }) {
  const data = profile.points;
  const xTick = (v: number) => `${(v * 100).toFixed(0)}%`;
  const tip = (metric: string, dp: number) =>
    function Tip({ active, payload, label }: { active?: boolean; payload?: TipPayload; label?: unknown }) {
      return active && payload?.length ? (
        <TooltipCard title={`Yield ${pct(label as number, 2)}`}
                     rows={[{ name: metric, value: num(payload[0].value as number, dp), color: series(1) }]} />
      ) : null;
    };
  const chart = (key: "clean" | "modified", label: string, dp: number, mark?: number) => (
    <ResponsiveContainer>
      <LineChart data={data} margin={{ top: 8, right: 12, bottom: 4, left: 0 }}>
        <CartesianGrid {...gridProps} />
        <XAxis dataKey="yield" type="number" domain={["dataMin", "dataMax"]} tickFormatter={xTick} {...axisProps} />
        <YAxis domain={["auto", "auto"]} width={48} tickFormatter={(v) => num(v, key === "clean" ? 0 : 1)} {...axisProps} axisLine={false} />
        <Tooltip cursor={{ stroke: "var(--axis)" }} content={tip(label, dp)} />
        <Line dataKey={key} stroke={series(1)} strokeWidth={2} dot={false} isAnimationActive={false}
              activeDot={{ r: 4, strokeWidth: 2, stroke: "var(--surface)" }} />
        {at && <ReferenceLine x={at.y} stroke="var(--axis)" />}
        {at && mark !== undefined && <ReferenceDot x={at.y} y={mark} r={5} fill={series(2)} stroke="var(--surface)" strokeWidth={2} />}
      </LineChart>
    </ResponsiveContainer>
  );
  const table = (
    <DataTable
      columns={["Yield", "Clean", "Mod. duration", "Convexity"]}
      rows={data.filter((_, i) => i % 4 === 0).map((p) => [pct(p.yield, 2), num(p.clean, 3), num(p.modified, 3), num(p.convexity, 2)])}
    />
  );
  return (
    <div className="grid gap-6 lg:grid-cols-2">
      <div>
        <h3 className="mb-2 text-xs font-medium text-ink-2">Clean price vs yield — convex, falls as yield rises</h3>
        <ChartPanel height={220} chart={chart("clean", "Clean price", 3, at?.clean)} table={table} />
      </div>
      <div>
        <h3 className="mb-2 text-xs font-medium text-ink-2">Modified duration vs yield</h3>
        <ChartPanel height={220} chart={chart("modified", "Modified duration", 3, at?.mod)} table={table} />
      </div>
    </div>
  );
}

export function PricerView() {
  const bonds = useBonds();
  const [bondId, setBondId] = useState("GS-718-2033");
  const [settlement, setSettlement] = useState(SAMPLE_DATE);
  const [mode, setMode] = useState<Mode>("price");
  const [price, setPrice] = useState("99.10");
  const [yieldPct, setYieldPct] = useState("7.25");

  const raw = mode === "price" ? Number(price) : Number(yieldPct) / 100;
  const inputOk = (mode === "price" ? price : yieldPct).trim() !== "" && Number.isFinite(raw) && (mode === "yield" || raw > 0);
  const validDate = /^\d{4}-\d{2}-\d{2}$/.test(settlement);
  const body = useDebounced(
    inputOk && validDate
      ? { quotes: [{ bond_id: bondId, settlement, ...(mode === "price" ? { clean_price: raw } : { yield: raw }) }] }
      : null,
  );
  const priced = usePost<PriceResponse>("/api/v1/price", body);
  const row = priced.data?.rows[0];
  const ok = row && !row.error ? row : null;

  const y = ok?.yield ?? null;
  const lo = y === null ? 0 : Math.max(-0.01, Math.floor((y - 0.05) * 100) / 100);
  const profilePath = validDate
    ? `/api/v1/bonds/${encodeURIComponent(bondId)}/profile?settlement=${settlement}&y_min=${lo}&y_max=${lo + 0.12}&points=97`
    : null;
  const profile = useGet<ProfileResponse>(useDebounced(profilePath));
  const schedule = useGet<ScheduleResponse>(
    useDebounced(validDate ? `/api/v1/bonds/${encodeURIComponent(bondId)}/schedule?settlement=${settlement}` : null),
  );
  const bond = bonds.byId.get(bondId);

  return (
    <>
      <PageHeader
        title="Pricer"
        description="Price one bond from a clean price or a yield. Everything updates as you type: yield or price, yield-to-worst across call dates, accrued interest and risk."
      />
      {bonds.error && <ErrorNote className="mb-6">{bonds.error}</ErrorNote>}

      <div className="grid gap-6 xl:grid-cols-3">
        <Card>
          <CardHeader title="Quote" subtitle="Settlement must fall inside the bond's life (and outside the final record window)." />
          <CardBody className="flex flex-col gap-4">
            <BondPicker bonds={bonds.data} value={bondId} onChange={setBondId} />
            <Field label="Settlement date">
              <Input type="date" value={settlement} onChange={(e) => setSettlement(e.target.value)} aria-invalid={!validDate} />
            </Field>
            <div className="flex flex-col gap-1.5">
              <span className="text-xs font-medium text-ink-2">Solve for</span>
              <Segmented label="Solve for" value={mode} onChange={setMode}
                         options={[{ value: "price", label: "Price → yield" }, { value: "yield", label: "Yield → price" }]} />
            </div>
            {mode === "price" ? (
              <Field label="Clean price (per 100 face)">
                <Input inputMode="decimal" value={price} onChange={(e) => setPrice(e.target.value)} aria-invalid={!inputOk} />
              </Field>
            ) : (
              <Field label="Yield (%)">
                <Input inputMode="decimal" value={yieldPct} onChange={(e) => setYieldPct(e.target.value)} aria-invalid={!inputOk} />
              </Field>
            )}
            {bond && (
              <div className="flex flex-wrap gap-1.5">
                <Badge tone="accent">{bond.market}</Badge>
                {bond.meta.rating && <Badge>{bond.meta.rating}</Badge>}
                {features(bond).map((f) => <Badge key={f}>{f}</Badge>)}
              </div>
            )}
          </CardBody>
        </Card>

        <Card className="xl:col-span-2">
          <CardHeader
            title="Result"
            subtitle={priced.serverMs !== null ? `Priced in ${priced.serverMs.toFixed(1)} ms on the server` : " "}
            action={ok?.workout_kind === "CALL" ? <Badge tone="accent">Yield-to-worst is to call {day(ok.workout_date)}</Badge> : null}
          />
          <CardBody>
            {priced.error && <ErrorNote>{priced.error}</ErrorNote>}
            {row?.error && <ErrorNote>{row.error}</ErrorNote>}
            {!row && !priced.error && <Skeleton className="h-44" />}
            {ok && (
              <StatGrid className={priced.loading ? "opacity-60 transition-opacity" : "transition-opacity"}>
                <Stat label="Clean price" value={num(ok.clean, 4)} caption="per 100 face" />
                <Stat label="Accrued interest" value={num(ok.accrued, 4)} caption={`dirty ${num(ok.dirty, 4)}`} />
                <Stat label="Yield to maturity" value={pct(ok.yield, 4)} caption={bond?.yield_convention === "SEBI_XIRR" ? "SEBI XIRR" : "street convention"} />
                <Stat label="Yield to worst" value={pct(ok.yield_to_worst ?? ok.yield, 4)}
                      caption={ok.workout_kind ? `${ok.workout_kind.toLowerCase()} · ${day(ok.workout_date)}` : "input was a yield"} />
                <Stat label="Macaulay duration" value={num(ok.macaulay, 3)} caption="years" />
                <Stat label="Modified duration" value={num(ok.modified, 3)} caption="% price change per 1% yield" />
                <Stat label="Convexity" value={num(ok.convexity, 2)} />
                <Stat label="DV01" value={num(ok.dv01, 5)} caption="price change per 1 bp" />
              </StatGrid>
            )}
            {bond && <div className="mt-6"><TermSheetSummary b={bond} /></div>}
          </CardBody>
        </Card>
      </div>

      <Card className="mt-6">
        <CardHeader title="Price–yield profile" subtitle="Two charts rather than one with two y-axes; the dot marks the current quote." />
        <CardBody>
          {profile.error ? <ErrorNote>{profile.error}</ErrorNote> : profile.data ? (
            <ProfileCharts profile={profile.data}
                           at={ok && ok.yield !== null && ok.clean !== null && ok.modified !== null
                             ? { y: ok.yield, clean: ok.clean, mod: ok.modified } : null} />
          ) : <Skeleton className="h-56" />}
        </CardBody>
      </Card>

      <Card className="mt-6">
        <CardHeader
          title="Cash-flow schedule"
          subtitle={schedule.data
            ? `${schedule.data.periods.length} periods · accrued ${num(schedule.data.accrued, 4)}${schedule.data.ex_coupon ? " · trading ex-coupon" : ""}`
            : "Coupon dates on the anchor grid, rolled on the holiday calendar."}
        />
        <CardBody>
          {schedule.error ? <ErrorNote>{schedule.error}</ErrorNote>
            : schedule.data ? <ScheduleChart periods={schedule.data.periods} /> : <Skeleton className="h-60" />}
        </CardBody>
      </Card>
    </>
  );
}
