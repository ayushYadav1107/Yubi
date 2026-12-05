"use client";

import { useMemo } from "react";

import { useGet } from "./api";
import type { TermSheet } from "./types";

/** Settlement date of the bundled sample quotes (and the curve's as-of date). */
export const SAMPLE_DATE = "2026-07-07";

export function useBonds() {
  const res = useGet<TermSheet[]>("/api/v1/bonds");
  const byId = useMemo(() => new Map((res.data ?? []).map((b) => [b.bond_id, b])), [res.data]);
  return { ...res, byId };
}

/** One-line description of a term sheet's structure, e.g. "Callable · Amortising · Quarterly". */
export function features(b: TermSheet): string[] {
  const out: string[] = [];
  if (b.frequency === 0) out.push("Zero coupon");
  if (b.calls.length) out.push("Callable");
  if (b.amortization.length) out.push("Amortising");
  if (b.redemption_price !== 100) out.push(`Redeems at ${b.redemption_price}`);
  if (b.frequency === 4) out.push("Quarterly");
  if (b.frequency === 12) out.push("Monthly");
  if (b.stub.startsWith("LONG")) out.push("Long stub");
  if (b.yield_convention === "SEBI_XIRR") out.push("SEBI XIRR");
  return out;
}
