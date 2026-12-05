"use client";

import { Bar, BarChart, CartesianGrid, Cell, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

import { axisProps, ChartPanel, DataTable, gridProps, Legend, series, type TipPayload, TooltipCard } from "@/components/charts";
import { day, num } from "@/lib/format";
import type { Period } from "@/lib/types";

/**
 * Cash flows per payment date, coupon and principal stacked. Flows the buyer
 * does not receive (paid before settlement / ex-coupon) are drawn as a faint wash.
 */
export function ScheduleChart({ periods, height = 240 }: { periods: Period[]; height?: number }) {
  const data = periods.map((p) => ({ ...p, owned: p.receivable !== false }));
  const someNotOwned = data.some((d) => !d.owned);
  return (
    <ChartPanel
      height={height}
      legend={
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
          <Legend items={[{ name: "Coupon", color: series(1) }, { name: "Principal", color: series(3) }]} />
          {someNotOwned && <span className="text-xs text-ink-2">Faded: not received by the buyer</span>}
        </div>
      }
      chart={
        <ResponsiveContainer>
          <BarChart data={data} margin={{ top: 8, right: 8, bottom: 4, left: 0 }} barCategoryGap="20%">
            <CartesianGrid {...gridProps} />
            <XAxis dataKey="payment_date" {...axisProps} minTickGap={24}
                   tickFormatter={(d: string) => d.slice(0, 7)} />
            <YAxis {...axisProps} axisLine={false} width={44} />
            <Tooltip
              cursor={{ fill: "var(--surface-2)" }}
              content={({ active, payload }) => {
                if (!active || !payload?.length) return null;
                const p = (payload as TipPayload)[0].payload as unknown as Period & { owned: boolean };
                return (
                  <TooltipCard
                    title={`${day(p.payment_date)}${p.owned ? "" : " · not received"}`}
                    rows={[
                      { name: "Coupon", value: num(p.coupon, 4), color: series(1) },
                      { name: "Principal", value: num(p.principal, 4), color: series(3) },
                      { name: "Total", value: num(p.cash_flow, 4) },
                      { name: "Outstanding", value: num(p.outstanding, 2) },
                    ]}
                  />
                );
              }}
            />
            {/* 2px surface gap between stacked segments via the stroke */}
            <Bar dataKey="coupon" stackId="cf" maxBarSize={24} isAnimationActive={false} stroke="var(--surface)" strokeWidth={1}>
              {/* rounded data-end only when the coupon is the top of its stack */}
              {data.map((d) => (
                <Cell key={d.index} fill={series(1)} fillOpacity={d.owned ? 1 : 0.25}
                      radius={(d.principal > 0 ? 0 : [4, 4, 0, 0]) as unknown as number} />
              ))}
            </Bar>
            <Bar dataKey="principal" stackId="cf" maxBarSize={24} radius={[4, 4, 0, 0]} isAnimationActive={false} stroke="var(--surface)" strokeWidth={1}>
              {data.map((d) => <Cell key={d.index} fill={series(3)} fillOpacity={d.owned ? 1 : 0.25} />)}
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      }
      table={
        <DataTable
          columns={["Pay date", "Accrual", "Coupon", "Principal", "Total", "Outstanding", "Received"]}
          rows={periods.map((p) => [
            day(p.payment_date), `${p.accrual_start} → ${p.accrual_end}`, num(p.coupon, 4), num(p.principal, 4),
            num(p.cash_flow, 4), num(p.outstanding, 2), p.receivable === null ? "–" : p.receivable ? "yes" : "no",
          ])}
        />
      }
    />
  );
}
