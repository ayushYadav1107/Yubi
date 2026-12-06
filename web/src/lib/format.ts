import type { QuoteIn } from "./types";

const DASH = "–";

const fixed = (dp: number) =>
  new Intl.NumberFormat("en-IN", { minimumFractionDigits: dp, maximumFractionDigits: dp });

/** 0.073429 -> "7.3429%" */
export function pct(v: number | null | undefined, dp = 4): string {
  return v == null || !Number.isFinite(v) ? DASH : `${fixed(dp).format(v * 100)}%`;
}

/** Plain number with fixed decimals; dash for null/NaN. */
export function num(v: number | null | undefined, dp = 4): string {
  return v == null || !Number.isFinite(v) ? DASH : fixed(dp).format(v);
}

/** Signed basis points: 12.34 -> "+12.3 bp". */
export function bp(v: number | null | undefined, dp = 1): string {
  if (v == null || !Number.isFinite(v)) return DASH;
  const s = fixed(dp).format(Math.abs(v));
  return `${v < 0 ? "−" : v > 0 ? "+" : ""}${s} bp`;
}

/** Signed value: -0.3 -> "−0.300". */
export function signed(v: number | null | undefined, dp = 3): string {
  if (v == null || !Number.isFinite(v)) return DASH;
  return `${v < 0 ? "−" : v > 0 ? "+" : ""}${fixed(dp).format(Math.abs(v))}`;
}

/** 1284 -> "1,284", 12900 -> "12.9K", 4.2e6 -> "4.2M" */
export function compact(v: number | null | undefined): string {
  if (v == null || !Number.isFinite(v)) return DASH;
  if (Math.abs(v) < 10_000) return new Intl.NumberFormat("en-US", { maximumFractionDigits: 0 }).format(v);
  return new Intl.NumberFormat("en-US", { notation: "compact", maximumFractionDigits: 1 }).format(v);
}

/** Axis bound: |v| x 1.3 rounded up to a clean step (1, 1.5, 2, 2.5, 3, 4, 5, 6, 8 x 10^k), keeping the sign. */
export function niceBound(v: number): number {
  if (!Number.isFinite(v) || v === 0) return 0;
  const a = Math.abs(v) * 1.3;
  const p = 10 ** Math.floor(Math.log10(a));
  const m = [1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10].find((k) => k * p >= a - 1e-12) ?? 10;
  return Math.sign(v) * m * p;
}

/** "2033-08-14" -> "14 Aug 2033" (timezone-proof: parsed as a calendar date). */
export function day(iso: string | null | undefined): string {
  if (!iso) return DASH;
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(Date.UTC(y, m - 1, d)).toLocaleDateString("en-GB", {
    day: "2-digit", month: "short", year: "numeric", timeZone: "UTC",
  });
}

/** Years between two ISO dates (ACT/365.25, display only). */
export function yearsBetween(a: string, b: string): number {
  return (Date.parse(b) - Date.parse(a)) / (365.25 * 86_400_000);
}

export interface ParsedQuotes {
  quotes: QuoteIn[];
  /** line-level problems; those lines are skipped */
  problems: string[];
}

/**
 * Parse pasted CSV `bond_id,settlement,clean_price,yield` (header optional,
 * comma/tab/semicolon separated). Yields may be given as decimals (0.0725)
 * or percent (7.25%). Row-level validity (exactly one of price/yield, known
 * bond, settlement in range) is left to the API, which reports it per row.
 */
export function parseQuotesCsv(text: string, defaultSettlement?: string): ParsedQuotes {
  const quotes: QuoteIn[] = [];
  const problems: string[] = [];
  const lines = text.split(/\r?\n/).map((l) => l.trim()).filter((l) => l && !l.startsWith("#"));
  lines.forEach((line, i) => {
    const cells = line.split(/[,\t;]/).map((c) => c.trim());
    if (i === 0 && /^bond_id$/i.test(cells[0])) return; // header
    const [bond_id, settlement, price, yld] = cells;
    if (!bond_id) {
      problems.push(`line ${i + 1}: missing bond_id`);
      return;
    }
    const q: QuoteIn = { bond_id, settlement: settlement || defaultSettlement || null };
    if (q.settlement && !/^\d{4}-\d{2}-\d{2}$/.test(q.settlement)) {
      problems.push(`line ${i + 1}: settlement must be YYYY-MM-DD`);
      return;
    }
    const p = price ? Number(price) : null;
    let y: number | null = null;
    if (yld) {
      y = yld.endsWith("%") ? Number(yld.slice(0, -1)) / 100 : Number(yld);
    }
    if ((p !== null && !Number.isFinite(p)) || (y !== null && !Number.isFinite(y))) {
      problems.push(`line ${i + 1}: price/yield is not a number`);
      return;
    }
    if (p !== null) q.clean_price = p;
    if (y !== null) q.yield = y;
    quotes.push(q);
  });
  return { quotes, problems };
}

/** Rows -> CSV text (nested objects flattened as `parent.child`). */
export function toCsv(rows: Record<string, unknown>[]): string {
  const flat = rows.map((r) => {
    const out: Record<string, unknown> = {};
    for (const [k, v] of Object.entries(r)) {
      if (v && typeof v === "object" && !Array.isArray(v)) {
        for (const [kk, vv] of Object.entries(v)) out[`${k}.${kk}`] = vv;
      } else out[k] = v;
    }
    return out;
  });
  const cols: string[] = [];
  flat.forEach((r) => Object.keys(r).forEach((k) => cols.includes(k) || cols.push(k)));
  const cell = (v: unknown) => {
    const s = v == null ? "" : String(v);
    return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
  };
  return [cols.join(","), ...flat.map((r) => cols.map((c) => cell(r[c])).join(","))].join("\n");
}

/** Plain-language category for a row the engine rejected (the engine's message stays the detail). */
const REJECTIONS: [RegExp, string][] = [
  [/unknown bond_id/, "Unknown bond"],
  [/before issue/, "Settles before issue"],
  [/on\/after redemption/, "Settles after maturity"],
  [/after the final/, "Inside final record window"],
  [/no future cash flows/, "No remaining cash flows"],
  [/implies a yield (above|below)/, "Price out of range"],
  [/must be positive/, "Invalid price"],
];

export function rejectionReason(message: string): string {
  return REJECTIONS.find(([re]) => re.test(message))?.[1] ?? "Rejected";
}
