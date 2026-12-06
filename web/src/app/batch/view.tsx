"use client";

import { Download, Play, Shuffle } from "lucide-react";
import { useMemo, useState } from "react";

import {
  Badge, Button, Card, CardBody, CardHeader, ErrorNote, Field, Input, Segmented, Stat, StatGrid, Table,
  Td, Textarea, Th,
} from "@/components/ui";
import { PageHeader } from "@/components/shell";
import { request, useGet } from "@/lib/api";
import { compact, day, num, parseQuotesCsv, pct, toCsv } from "@/lib/format";
import { SAMPLE_DATE, useBonds } from "@/lib/market";
import type { PriceResponse, QuoteIn, TermSheet } from "@/lib/types";

const SHOW_ROWS = 300;

/** Small deterministic PRNG so a "stress set" is reproducible from its seed. */
function mulberry32(seed: number) {
  return () => {
    seed |= 0;
    seed = (seed + 0x6d2b79f5) | 0;
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function stressQuotes(bonds: TermSheet[], n: number, seed: number): QuoteIn[] {
  const rnd = mulberry32(seed);
  const iso = (ms: number) => new Date(ms).toISOString().slice(0, 10);
  return Array.from({ length: n }, () => {
    const b = bonds[Math.floor(rnd() * bonds.length)];
    const a = Date.parse(b.issue_date);
    const z = Date.parse(b.maturity_date);
    const settlement = iso(a + rnd() * (z - a));
    return rnd() < 0.5
      ? { bond_id: b.bond_id, settlement, yield: Math.round(rnd() * 1500) / 1e4 }
      : { bond_id: b.bond_id, settlement, clean_price: Math.round((80 + rnd() * 40) * 100) / 100 };
  });
}

function quotesToCsv(quotes: QuoteIn[]): string {
  return ["bond_id,settlement,clean_price,yield",
    ...quotes.map((q) => [q.bond_id, q.settlement ?? "", q.clean_price ?? "", q.yield ?? ""].join(","))].join("\n");
}

export function BatchView() {
  const bonds = useBonds();
  const samples = useGet<QuoteIn[]>("/api/v1/samples/quotes");
  const [text, setText] = useState<string | null>(null);
  const [n, setN] = useState("10000");
  const [seed, setSeed] = useState(7);
  const [result, setResult] = useState<{ res: PriceResponse; ms: number | null; rtt: number } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [filter, setFilter] = useState<"all" | "errors">("all");

  // Until the user edits, the box shows the bundled sample quotes.
  const csv = text ?? (samples.data ? quotesToCsv(samples.data) : "");
  const parsed = useMemo(() => parseQuotesCsv(csv, SAMPLE_DATE), [csv]);

  async function run() {
    setBusy(true);
    setError(null);
    try {
      const r = await request<PriceResponse>("/api/v1/price", { quotes: parsed.quotes });
      setResult({ res: r.data, ms: r.serverMs, rtt: r.roundTripMs });
      setFilter("all");
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  function generate() {
    const count = Math.min(100_000, Math.max(1, Math.floor(Number(n) || 0)));
    if (!bonds.data) return;
    setText(quotesToCsv(stressQuotes(bonds.data, count, seed)));
    setSeed((s) => s + 1);
    setResult(null);
  }

  function download() {
    if (!result) return;
    const blob = new Blob([toCsv(result.res.rows as unknown as Record<string, unknown>[])], { type: "text/csv" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = "priced.csv";
    a.click();
    URL.revokeObjectURL(a.href);
  }

  const rows = result?.res.rows ?? [];
  const shown = (filter === "errors" ? rows.filter((r) => r.error) : rows).slice(0, SHOW_ROWS);
  const s = result?.res.summary;

  return (
    <>
      <PageHeader
        title="Batch pricing"
        description="Paste quotes (CSV) or generate a seeded stress set, then price the whole book in one request. A bad row gets its own error and never stops the batch."
      />

      <div className="grid gap-6 xl:grid-cols-3">
        <Card className="xl:col-span-2">
          <CardHeader
            title="Quotes"
            subtitle="bond_id, settlement, clean_price, yield (one of price/yield per row; yield as 0.0725 or 7.25%)"
            action={<span className="num text-xs text-ink-2">{compact(parsed.quotes.length)} rows</span>}
          />
          <CardBody className="flex flex-col gap-3">
            <Textarea rows={12} spellCheck={false} value={csv} onChange={(e) => setText(e.target.value)}
                      aria-label="Quotes CSV" />
            {parsed.problems.length > 0 && (
              <ErrorNote>
                {parsed.problems.length} line(s) skipped: {parsed.problems.slice(0, 3).join("; ")}
                {parsed.problems.length > 3 ? " …" : ""}
              </ErrorNote>
            )}
            <div className="flex flex-wrap items-end gap-3">
              <Button onClick={run} loading={busy} disabled={!parsed.quotes.length}>
                {!busy && <Play className="size-4" />} Price {compact(parsed.quotes.length)} quotes
              </Button>
              <Button variant="secondary" onClick={() => { setText(null); setResult(null); }}>Load samples</Button>
            </div>
          </CardBody>
        </Card>

        <Card>
          <CardHeader title="Stress set" subtitle="Random registry bonds, settlement dates across each bond's life, yields 0–15% or prices 80–120." />
          <CardBody className="flex flex-col gap-4">
            <Field label="Rows" hint="up to 100,000 per request">
              <Input inputMode="numeric" value={n} onChange={(e) => setN(e.target.value)} />
            </Field>
            <Button variant="secondary" onClick={generate} disabled={!bonds.data}>
              <Shuffle className="size-4" /> Generate (seed {seed})
            </Button>
            <p className="text-xs leading-relaxed text-ink-2">
              Some rows fail on purpose: settlements inside a final record-date window, or prices an amortising bond
              cannot reach. They come back flagged; every other row is still priced.
            </p>
          </CardBody>
        </Card>
      </div>

      {error && <ErrorNote className="mt-6">{error}</ErrorNote>}

      {result && s && (
        <Card className="mt-6">
          <CardHeader
            title="Results"
            subtitle={rows.length > SHOW_ROWS ? `Showing the first ${SHOW_ROWS} of ${compact(rows.length)} rows; download for all.` : undefined}
            action={
              <div className="flex items-center gap-2">
                <Segmented label="Row filter" value={filter} onChange={setFilter}
                           options={[{ value: "all", label: "All" }, { value: "errors", label: `Errors (${s.failed})` }]} />
                <Button variant="secondary" size="sm" onClick={download}><Download className="size-4" /> CSV</Button>
              </div>
            }
          />
          <CardBody>
            <StatGrid className="lg:grid-cols-5">
              <Stat label="Rows" value={compact(s.rows)} />
              <Stat label="Priced" value={compact(s.ok)} caption={`${((s.ok / s.rows) * 100).toFixed(1)}%`} />
              <Stat label="Row errors" value={compact(s.failed)} caption="isolated, batch unaffected" />
              <Stat label="Engine time" value={`${s.elapsed_ms.toFixed(1)} ms`} caption={`${compact(s.rows / (s.elapsed_ms / 1000))} rows/s`} />
              <Stat label="Round trip" value={`${result.rtt.toFixed(0)} ms`} caption={result.ms !== null ? `server ${result.ms.toFixed(0)} ms incl. JSON` : undefined} />
            </StatGrid>
          </CardBody>
          <Table>
            <thead>
              <tr>
                <Th>Bond</Th><Th>Settlement</Th><Th>Input</Th><Th align="right">Clean</Th><Th align="right">Accrued</Th>
                <Th align="right">Yield</Th><Th align="right">YTW</Th><Th align="right">Mod. dur.</Th>
                <Th align="right">Convexity</Th><Th align="right">DV01</Th>
              </tr>
            </thead>
            <tbody>
              {shown.map((r, i) => (
                <tr key={i} className={r.error ? "bg-critical/5" : "hover:bg-surface-2/60"}>
                  <Td className="font-medium">{r.bond_id}</Td>
                  <Td className="num">{day(r.settlement)}</Td>
                  <Td>{r.input ? <Badge>{r.input}</Badge> : "–"}</Td>
                  {r.error ? (
                    <Td colSpan={7} className="whitespace-normal"><Badge tone="critical">error</Badge> <span className="ml-2 text-xs text-ink">{r.error}</span></Td>
                  ) : (
                    <>
                      <Td align="right">{num(r.clean, 4)}</Td>
                      <Td align="right">{num(r.accrued, 4)}</Td>
                      <Td align="right">{pct(r.yield, 4)}</Td>
                      <Td align="right">{r.yield_to_worst !== null ? pct(r.yield_to_worst, 4) : "–"}</Td>
                      <Td align="right">{num(r.modified, 3)}</Td>
                      <Td align="right">{num(r.convexity, 2)}</Td>
                      <Td align="right">{num(r.dv01, 5)}</Td>
                    </>
                  )}
                </tr>
              ))}
            </tbody>
          </Table>
        </Card>
      )}
    </>
  );
}
