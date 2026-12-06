"use client";

import { Search } from "lucide-react";
import { useState } from "react";

import { ScheduleChart } from "@/components/schedule-chart";
import { Badge, Card, CardBody, CardHeader, cn, ErrorNote, Input, Skeleton } from "@/components/ui";
import { PageHeader } from "@/components/shell";
import { useGet } from "@/lib/api";
import { day, num, pct, yearsBetween } from "@/lib/format";
import { features, useBonds } from "@/lib/market";
import type { ScheduleResponse, TermSheet } from "@/lib/types";

function Detail({ b }: { b: TermSheet }) {
  const schedule = useGet<ScheduleResponse>(`/api/v1/bonds/${encodeURIComponent(b.bond_id)}/schedule`);
  const fields: [string, string][] = [
    ["Market preset", b.market],
    ["Coupon", b.frequency ? `${pct(b.coupon_rate, 3)}, ${b.frequency}× a year` : "zero coupon"],
    ["Issue date", day(b.issue_date)],
    ["Maturity date", day(b.maturity_date)],
    ["Day count", b.day_count],
    ["Holiday calendar", b.calendar],
    ["Payment roll", b.payment_roll],
    ["Maturity roll", b.maturity_roll],
    ["Stub", b.stub.replaceAll("_", " ").toLowerCase()],
    ["End-of-month rule", b.end_of_month ? "yes" : "no"],
    ["Redemption", `${num(b.redemption_price, 2)} per 100`],
    ["Yield convention", b.yield_convention],
    ["Quote basis", b.quote_basis.toLowerCase()],
    ["Settlement", `T+${b.settlement_days}`],
    ["Record date", `${b.record_days} days before coupon`],
    ["Redemption accrual adjusted", b.redemption_accrual_adjusted ? "yes" : "no"],
  ];
  return (
    <div className="flex flex-col gap-6">
      <Card>
        <CardHeader
          title={b.bond_id}
          subtitle={[b.meta.issuer, b.meta.sector].filter(Boolean).join(" · ")}
          action={b.meta.rating ? <Badge tone="accent">{b.meta.rating}</Badge> : undefined}
        />
        <CardBody>
          <dl className="grid grid-cols-1 gap-x-8 gap-y-2 text-sm md:grid-cols-2">
            {fields.map(([k, v]) => (
              <div key={k} className="flex justify-between gap-3 border-b border-line pb-1.5">
                <dt className="text-ink-2">{k}</dt>
                <dd className="num text-right text-ink">{v}</dd>
              </div>
            ))}
          </dl>
          {(b.calls.length > 0 || b.amortization.length > 0) && (
            <div className="mt-5 grid gap-5 md:grid-cols-2">
              {b.calls.length > 0 && (
                <div>
                  <h3 className="mb-2 text-xs font-medium text-ink-2">Call schedule</h3>
                  <ul className="flex flex-col gap-1 text-sm">
                    {b.calls.map((c) => (
                      <li key={c.date} className="num flex justify-between"><span>{day(c.date)}</span><span>at {num(c.price, 2)}</span></li>
                    ))}
                  </ul>
                </div>
              )}
              {b.amortization.length > 0 && (
                <div>
                  <h3 className="mb-2 text-xs font-medium text-ink-2">Amortisation (per 100 original face)</h3>
                  <ul className="flex flex-col gap-1 text-sm">
                    {b.amortization.map((a) => (
                      <li key={a.date} className="num flex justify-between"><span>{day(a.date)}</span><span>{num(a.amount, 2)}</span></li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          )}
        </CardBody>
      </Card>
      <Card>
        <CardHeader title="Full cash-flow schedule" subtitle="All periods from issue; rolled payment dates; coupons computed on unadjusted accrual dates." />
        <CardBody>
          {schedule.error ? <ErrorNote>{schedule.error}</ErrorNote>
            : schedule.data ? <ScheduleChart periods={schedule.data.periods} height={260} /> : <Skeleton className="h-64" />}
        </CardBody>
      </Card>
    </div>
  );
}

export function BondsView() {
  const bonds = useBonds();
  const [q, setQ] = useState("");
  const [picked, setPicked] = useState<string | null>(null);
  const list = (bonds.data ?? []).filter((b) =>
    `${b.bond_id} ${b.meta.issuer ?? ""} ${b.market} ${b.meta.sector ?? ""}`.toLowerCase().includes(q.toLowerCase()));
  const selected = bonds.byId.get(picked ?? "") ?? list[0];

  return (
    <>
      <PageHeader
        title="Term sheets"
        description="The bond registry the engine prices: market presets (Indian G-Sec and corporate, US Treasury, Eurobond) with stubs, calls, amortisation, premium redemption and record dates."
      />
      {bonds.error && <ErrorNote className="mb-6">{bonds.error}</ErrorNote>}
      <div className="grid gap-6 xl:grid-cols-3">
        <Card className="self-start">
          <CardBody className="pt-4">
            <div className="relative mb-3">
              <Search className="pointer-events-none absolute top-2.5 left-3 size-4 text-ink-2" aria-hidden />
              <Input className="pl-9" placeholder="Search bonds" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search bonds" />
            </div>
            {!bonds.data ? <Skeleton className="h-96" /> : (
              <ul className="flex flex-col gap-1">
                {list.map((b) => {
                  const active = selected?.bond_id === b.bond_id;
                  return (
                    <li key={b.bond_id}>
                      <button
                        type="button"
                        onClick={() => setPicked(b.bond_id)}
                        aria-current={active || undefined}
                        className={cn("w-full cursor-pointer rounded-lg px-3 py-2.5 text-left transition-colors",
                          active ? "bg-accent-wash" : "hover:bg-surface-2")}
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="truncate text-sm font-medium text-ink">{b.bond_id}</span>
                          <span className="num shrink-0 text-xs text-ink-2">
                            {b.frequency ? pct(b.coupon_rate, 2) : "zero"} · {yearsBetween(b.issue_date, b.maturity_date).toFixed(0)}y
                          </span>
                        </div>
                        <div className="mt-0.5 truncate text-xs text-ink-2">{b.meta.issuer ?? b.market}</div>
                        <div className="mt-1.5 flex flex-wrap gap-1">
                          <Badge>{b.market}</Badge>
                          {features(b).slice(0, 3).map((f) => <Badge key={f}>{f}</Badge>)}
                        </div>
                      </button>
                    </li>
                  );
                })}
                {list.length === 0 && <li className="px-3 py-6 text-center text-sm text-ink-2">No bonds match “{q}”.</li>}
              </ul>
            )}
          </CardBody>
        </Card>
        <div className="xl:col-span-2">{selected ? <Detail key={selected.bond_id} b={selected} /> : <Skeleton className="h-96" />}</div>
      </div>
    </>
  );
}
