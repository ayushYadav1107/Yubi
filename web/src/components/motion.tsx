"use client";

import { useEffect, useState } from "react";

/** Counts up to `value` once it arrives (ease-out, ~0.9 s); instant under reduced motion. */
export function CountUp({ value, format, ms = 900 }: {
  value: number | null | undefined; format: (v: number) => string; ms?: number;
}) {
  const [v, setV] = useState<number | null>(null);
  useEffect(() => {
    if (value == null || !Number.isFinite(value)) return;
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) {
      // eslint-disable-next-line react-hooks/set-state-in-effect -- no animation: show the value
      setV(value);
      return;
    }
    let raf = 0;
    const t0 = performance.now();
    const step = (t: number) => {
      const k = Math.min(1, (t - t0) / ms);
      setV(value * (1 - (1 - k) ** 3));
      if (k < 1) raf = requestAnimationFrame(step);
    };
    raf = requestAnimationFrame(step);
    return () => cancelAnimationFrame(raf);
  }, [value, ms]);
  return <span className="num">{v === null ? "–" : format(v)}</span>;
}
