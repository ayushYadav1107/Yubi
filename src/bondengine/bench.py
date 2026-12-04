"""Throughput and latency benchmarks for the vectorised engine.

    python -m bondengine.bench --n 100000

Phases are timed separately so the cost model is explicit:
  * build (cold): schedule generation + flattening (Python, memoised)
  * build (warm): same book again, served from the flow cache
  * price / yield / ytw: pure NumPy numeric phase on the flat book
  * single-instrument latency: p50 / p99 of a 1-row request (API path)
"""
from __future__ import annotations

import argparse
import json
import platform
import random
import time
from pathlib import Path

import numpy as np

from . import engine as eng
from .schedule import build_schedule
from .synthetic import random_bonds, random_settlement


def _timed(fn, *args):
    t0 = time.perf_counter()
    out = fn(*args)
    return out, time.perf_counter() - t0


def run(n: int = 100_000, unique_bonds: int = 20_000, seed: int = 7, latency_samples: int = 2000) -> dict:
    rng = random.Random(seed)
    pool = random_bonds(unique_bonds, seed=seed)
    # Unfiltered draws: a few rows legitimately fail (settlement after the final
    # record date, unreachable prices) and are reported as failed_rows.
    bonds = [rng.choice(pool) for _ in range(n)]
    sets = [random_settlement(rng, b) for b in bonds]
    yields = np.array([rng.uniform(0.0, 0.15) for _ in range(n)])

    for cache in (eng.instrument_flows, eng.schedule_arrays, build_schedule):
        cache.cache_clear()
    book, t_build_cold = _timed(eng.build_book, bonds, sets)
    book, t_build_warm = _timed(eng.build_book, bonds, sets)
    priced, t_price = _timed(eng.price_from_yield, book, yields)
    solved, t_yield = _timed(eng.yield_from_price, book, priced.clean)
    ytw, t_ytw = _timed(eng.yield_to_worst_batch, bonds, sets, priced.clean)

    lat = []
    for i in range(latency_samples):
        j = i % n
        t0 = time.perf_counter()
        eng.yield_batch([bonds[j]], [sets[j]], priced.clean[j:j + 1])
        lat.append((time.perf_counter() - t0) * 1e6)
    lat = np.array(lat)

    max_err = float(np.nanmax(np.abs(solved.yield_ - yields)))
    return {
        "environment": {"python": platform.python_version(), "numpy": np.__version__,
                        "machine": platform.machine(), "processor": platform.processor() or "n/a"},
        "instruments": n,
        "cash_flows": int(book.t.size),
        "failed_rows": int(sum(e is not None for e in solved.errors)),
        "seconds": {"build_cold": t_build_cold, "build_warm": t_build_warm, "price_from_yield": t_price,
                    "yield_from_price": t_yield, "yield_to_worst_incl_build": t_ytw},
        "throughput_per_sec": {"price_from_yield": n / t_price, "yield_from_price": n / t_yield,
                               "end_to_end_cold": n / (t_build_cold + t_yield)},
        "solver_iterations": solved.iterations,
        "round_trip_max_abs_yield_error": max_err,
        "single_request_latency_us": {"p50": float(np.percentile(lat, 50)), "p99": float(np.percentile(lat, 99))},
    }


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--n", type=int, default=100_000)
    ap.add_argument("--unique-bonds", type=int, default=20_000)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--json", help="write results to this file")
    a = ap.parse_args(argv)
    res = run(a.n, a.unique_bonds, a.seed)
    print(json.dumps(res, indent=2))
    if a.json:
        out = Path(a.json)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(res, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
