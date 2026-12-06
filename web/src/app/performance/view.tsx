"use client";

import { Gauge, Timer } from "lucide-react";
import { useState } from "react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

import {
  axisProps, ChartPanel, DataTable, endLabel, gridProps, paddedDomain, series, type TipPayload, TooltipCard,
} from "@/components/charts";
import { Button, Card, CardBody, CardHeader, ErrorNote, Segmented, Stat, StatGrid } from "@/components/ui";
import { PageHeader } from "@/components/shell";
import { request } from "@/lib/api";
import { compact, num } from "@/lib/format";
import { SAMPLE_DATE } from "@/lib/market";
import type { BenchResult, PriceResponse } from "@/lib/types";

const SIZES = ["20000", "50000", "100000", "200000"] as const;
type Size = (typeof SIZES)[number];

const SecondsLabel = endLabel((v) => `${num(v, 2)}s`);

function quantile(sorted: number[], q: number) {
  return sorted[Math.min(sorted.length - 1, Math.floor(q * sorted.length))];
}

export function PerformanceView() {
  const [n, setN] = useState<Size>("50000");
  const [bench, setBench] = useState<BenchResult | null>(null);
  const [benchErr, setBenchErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const [lat, setLat] = useState<{ p50: number; p95: number; p99: number; server: number; count: number } | null>(null);
  const [latBusy, setLatBusy] = useState(false);
  const [latErr, setLatErr] = useState<string | null>(null);

  async function runBench() {
    setBusy(true);
    setBenchErr(null);
    try {
      const count = Number(n);
      const r = await request<BenchResult>("/api/v1/benchmark", {
        n: count, unique_bonds: Math.max(1000, Math.floor(count / 5)), latency_samples: 500,
      });
      setBench(r.data);
    } catch (e) {
      setBenchErr((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function runLatency() {
    setLatBusy(true);
    setLatErr(null);
    try {
      const body = { quotes: [{ bond_id: "GS-718-2033", settlement: SAMPLE_DATE, clean_price: 99.1 }] };
      const rtt: number[] = [];
      const srv: number[] = [];
      for (let i = 0; i < 100; i++) {
        const r = await request<PriceResponse>("/api/v1/price", body);
        rtt.push(r.roundTripMs);
        if (r.serverMs !== null) srv.push(r.serverMs);
      }
      rtt.sort((a, b) => a - b);
      srv.sort((a, b) => a - b);
      setLat({ p50: quantile(rtt, 0.5), p95: quantile(rtt, 0.95), p99: quantile(rtt, 0.99), server: quantile(srv, 0.5), count: rtt.length });
    } catch (e) {
      setLatErr((e as Error).message);
    } finally {
      setLatBusy(false);
    }
  }

  const phases = bench ? [
    { phase: "Build book (cold)", s: bench.seconds.build_cold },
    { phase: "Build book (warm)", s: bench.seconds.build_warm },
    { phase: "Price from yield", s: bench.seconds.price_from_yield },
    { phase: "Yield from price", s: bench.seconds.yield_from_price },
    { phase: "Yield to worst (incl. build)", s: bench.seconds.yield_to_worst_incl_build },
  ] : [];

  return (
    <>
      <PageHeader
        title="Performance"
        description="Run the engine's benchmark on the server with seeded synthetic bonds, or measure single-quote latency from this browser through the dashboard's proxy."
      />

      <div className="grid gap-6 xl:grid-cols-3">
        <Card className="xl:col-span-2">
          <CardHeader
            title="Throughput benchmark"
            subtitle="Random bonds of every supported structure; yields priced, then solved back from the prices."
            action={
              <div className="flex items-center gap-2">
                <Segmented label="Instruments" value={n} onChange={setN} options={SIZES.map((s) => ({ value: s, label: compact(Number(s)) }))} />
                <Button onClick={runBench} loading={busy}>{!busy && <Gauge className="size-4" />} Run</Button>
              </div>
            }
          />
          <CardBody>
            {benchErr && <ErrorNote className="mb-4">{benchErr}</ErrorNote>}
            {busy && <p className="mb-4 text-sm text-ink-2">Running: building fresh schedules is the slow part (cold caches by design) …</p>}
            {!bench ? (
              !busy && <p className="py-12 text-center text-sm text-ink-2">Choose a size and press Run. 50k instruments take roughly 10–20 seconds.</p>
            ) : (
              <>
                <StatGrid className="mb-6">
                  <Stat label="Price from yield" value={`${compact(bench.throughput_per_sec.price_from_yield)}/s`} caption="numeric kernel" />
                  <Stat label="Yield from price" value={`${compact(bench.throughput_per_sec.yield_from_price)}/s`} caption={`≤ ${bench.solver_iterations} Newton iterations`} />
                  <Stat label="Single request" value={`${num(bench.single_request_latency_us.p50 / 1000, 2)} ms`} caption={`p99 ${num(bench.single_request_latency_us.p99 / 1000, 2)} ms (in process)`} />
                  <Stat label="Round-trip error" value={bench.round_trip_max_abs_yield_error.toExponential(1)} caption="max |yield − solved yield|" />
                  <Stat label="Instruments" value={compact(bench.instruments)} caption={`${compact(bench.cash_flows)} cash flows`} />
                  <Stat label="Failed rows" value={compact(bench.failed_rows)} caption="record-date windows, unreachable prices" />
                  <Stat label="End to end (cold)" value={`${compact(bench.throughput_per_sec.end_to_end_cold)}/s`} caption="incl. schedule generation" />
                  <Stat label="Environment" value={`Python ${bench.environment.python}`} caption={`NumPy ${bench.environment.numpy} · ${bench.environment.machine}`} />
                </StatGrid>
                <h3 className="mb-2 text-xs font-medium text-ink-2">Time per phase (seconds)</h3>
                <ChartPanel
                  height={200}
                  chart={
                    <ResponsiveContainer>
                      <BarChart data={phases} layout="vertical" margin={{ top: 0, right: 16, bottom: 0, left: 8 }}>
                        <CartesianGrid {...gridProps} vertical horizontal={false} />
                        <XAxis type="number" {...axisProps} domain={paddedDomain} tickFormatter={(v) => num(v, 1)} />
                        <YAxis type="category" dataKey="phase" width={190} {...axisProps} axisLine={false} />
                        <Tooltip cursor={{ fill: "var(--surface-2)" }} content={({ active, payload }) =>
                          active && payload?.length ? (
                            <TooltipCard title={String((payload as TipPayload)[0].payload?.phase)}
                                         rows={[{ name: "Seconds", value: num((payload as TipPayload)[0].value as number, 3), color: series(1) }]} />
                          ) : null} />
                        <Bar dataKey="s" fill={series(1)} maxBarSize={18} radius={[0, 4, 4, 0]} isAnimationActive={false}
                             label={SecondsLabel} />
                      </BarChart>
                    </ResponsiveContainer>
                  }
                  table={<DataTable columns={["Phase", "Seconds"]} rows={phases.map((p) => [p.phase, num(p.s, 4)])} />}
                />
              </>
            )}
          </CardBody>
        </Card>

        <Card className="self-start">
          <CardHeader title="Latency from this browser" subtitle="100 sequential single-quote requests through the Next.js proxy to the API." />
          <CardBody className="flex flex-col gap-5">
            <Button variant="secondary" onClick={runLatency} loading={latBusy}>{!latBusy && <Timer className="size-4" />} Measure</Button>
            {latErr && <ErrorNote>{latErr}</ErrorNote>}
            {lat && (
              <StatGrid className="grid-cols-2 sm:grid-cols-2 lg:grid-cols-2">
                <Stat label="p50 round trip" value={`${num(lat.p50, 1)} ms`} />
                <Stat label="p95" value={`${num(lat.p95, 1)} ms`} />
                <Stat label="p99" value={`${num(lat.p99, 1)} ms`} />
                <Stat label="Server share (p50)" value={`${num(lat.server, 2)} ms`} caption="from Server-Timing" />
              </StatGrid>
            )}
            <p className="text-xs leading-relaxed text-ink-2">
              The gap between round trip and server time is the network, the proxy hop and JSON parsing; the engine itself
              prices one quote in well under a millisecond.
            </p>
          </CardBody>
        </Card>
      </div>
    </>
  );
}
