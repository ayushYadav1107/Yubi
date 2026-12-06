"""Parity command-line interface:  python -m bondengine <command> [options]

Commands
  price       price quotes (clean price -> yield/YTW, or yield -> price) + risk
  analytics   pricing + Z/G-spread, effective duration, key rates, scenarios
  schedule    cash-flow schedule of one bond (optionally from a settlement date)
  bookbuild   allot a primary issue from a bid book
  elasticity  fit demand elasticity from a bid book and quote clearing yields
  generate    write a seeded synthetic stress dataset (term sheets + quotes)
  verify      engine vs 50-digit oracle parity on sample + random bonds
  bench       throughput / latency benchmark
  demo        run everything end-to-end on the sample data (writes out/)
  serve       run the HTTP API (FastAPI + uvicorn; docs at /docs)
"""
from __future__ import annotations

import argparse
import csv
import json
import random
import sys
import time
from datetime import date
from pathlib import Path

import numpy as np

from . import bench as bench_mod
from . import demand as dm
from . import engine as eng
from . import reference as ref
from . import service as svc
from .curve import load_curve
from .io import DEFAULTS, load_bonds
from .schedule import SettlementError
from .synthetic import random_bonds, random_settlement


# ------------------------------------------------------------------ output
def _fmt(v, width: int) -> str:
    if v is None:
        s = "-"
    elif isinstance(v, float):
        s = f"{v:.6f}" if abs(v) < 1e6 else f"{v:.4g}"
    else:
        s = str(v)
    return s[:width].rjust(width)


def print_table(rows: list[dict], cols: list[tuple[str, str, int]], file=sys.stdout) -> None:
    """cols: (key, header, width)."""
    print("  ".join(h.rjust(w) for _, h, w in cols), file=file)
    print("  ".join("-" * w for *_, w in cols), file=file)
    for r in rows:
        print("  ".join(_fmt(r.get(k), w) for k, _, w in cols), file=file)


def _flatten(row: dict) -> dict:
    out = {}
    for k, v in row.items():
        if isinstance(v, dict):
            for kk, vv in v.items():
                out[f"{k}.{kk}"] = vv
        else:
            out[k] = v
    return out


def write_csv(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    flat = [_flatten(r) for r in rows]
    keys: list[str] = []
    for r in flat:
        keys += [k for k in r if k not in keys]
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        w.writerows(flat)


def write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, default=str), encoding="utf-8")


def _bonds(args) -> dict:
    return {b.bond_id: b for b in load_bonds(args.bonds)}


def _bond(args):
    bonds = _bonds(args)
    if args.bond_id not in bonds:
        raise SystemExit(f"error: bond {args.bond_id!r} not in {args.bonds}; have {sorted(bonds)}")
    return bonds[args.bond_id]


PRICE_COLS = [("bond_id", "bond", 20), ("settlement", "settle", 10), ("input", "in", 5),
              ("clean", "clean", 11), ("accrued", "accrued", 9), ("yield", "yield", 9),
              ("yield_to_worst", "ytw", 9), ("workout_kind", "workout", 8), ("modified", "mod dur", 9),
              ("convexity", "convex", 9), ("dv01", "dv01", 9), ("error", "error", 30)]


# ---------------------------------------------------------------- commands
def cmd_price(args) -> int:
    rows = svc.price_quotes(_bonds(args), svc.load_quotes(args.quotes, args.settle)).rows
    print_table(rows, PRICE_COLS)
    if args.out:
        write_csv(Path(args.out), rows)
        print(f"\nwrote {args.out}")
    return 0


def cmd_analytics(args) -> int:
    rows = svc.analytics(_bonds(args), svc.load_quotes(args.quotes, args.settle), load_curve(args.curve))
    cols = [("bond_id", "bond", 20), ("yield", "yield", 9), ("z_spread_bp", "Z bp", 8),
            ("g_spread_bp", "G bp", 8), ("effective_duration", "eff dur", 9),
            ("effective_convexity", "eff cvx", 9), ("pv01", "pv01", 9), ("error", "error", 30)]
    print_table(rows, cols)
    ok = [r for r in rows if r.get("scenario_pnl")]
    if ok:
        names = list(ok[0]["scenario_pnl"])
        print("\nScenario P&L (dirty price change per 100, Z-spread held):")
        print_table([{"bond_id": r["bond_id"], **{n: r["scenario_pnl"][n] for n in names}} for r in ok],
                    [("bond_id", "bond", 20)] + [(n, n.split(" (")[0], 10) for n in names])
    if args.out:
        write_csv(Path(args.out), rows)
        print(f"\nwrote {args.out}")
    return 0


def cmd_schedule(args) -> int:
    t = svc.schedule_table(_bond(args), args.settle)
    print(f"{args.bond_id}  accrued={t['accrued']}  ex_coupon={t['ex_coupon']}")
    print_table(t["periods"], [("index", "#", 3), ("accrual_start", "start", 10), ("accrual_end", "end", 10),
                               ("payment_date", "pay", 10), ("regular", "reg", 5), ("outstanding", "outst", 10),
                               ("coupon", "coupon", 12), ("principal", "principal", 12),
                               ("receivable", "buyer", 5)])
    if args.out:
        write_csv(Path(args.out), t["periods"])
    return 0


def cmd_bookbuild(args) -> int:
    r = svc.bookbuild(dm.load_bids(args.bids), args.size, args.green_shoe, args.max_yield, args.rule, args.lot)
    for k in ("rule", "cutoff_yield", "total_allotted", "total_bids", "subscription",
              "fully_subscribed", "weighted_avg_yield", "notes"):
        print(f"{k:>20}: {r[k]}")
    print()
    print_table([a for a in r["allotments"] if a["allotted"] > 0],
                [("bidder", "bidder", 8), ("yield", "yield", 9), ("amount", "bid", 8),
                 ("allotted", "allotted", 9), ("time", "time", 5)])
    if args.out:
        write_json(Path(args.out), r)
        print(f"\nwrote {args.out}")
    return 0


def cmd_elasticity(args) -> int:
    r = svc.elasticity_report(_bond(args), args.settle, dm.load_bids(args.bids),
                              [float(s) for s in args.sizes.split(",")], args.sims, args.seed)
    print("fit:", json.dumps(r["fit"], indent=2))
    print(f"demand semi-elasticity dlnQ/dy: {r['demand_yield_semi_elasticity']:.2f}")
    print_table(r["clearing"], [("size", "size", 8), ("price", "clearing px", 12), ("yield", "yield", 10)])
    for c in r["clearing"]:
        print(f"  size {c['size']:g}: 95% yield band [{c['yield_ci95'][0]:.4%}, {c['yield_ci95'][1]:.4%}]")
    print("note:", r["caveat"])
    if args.out:
        write_json(Path(args.out), r)
    return 0


def cmd_generate(args) -> int:
    """Synthetic stress data: term sheets + quotes priced off random yields so
    every quote is realistic (and its true yield is known for checking)."""
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    bonds = random_bonds(args.n, seed=args.seed)
    rng = random.Random(args.seed + 1)
    sets = [random_settlement(rng, b) for b in bonds]
    ys = np.array([rng.uniform(0.02, 0.14) for _ in bonds])
    res = eng.price_batch(bonds, sets, ys)
    write_json(out / "bonds.json", [b.to_dict() for b in bonds])
    rows = [{"bond_id": b.bond_id, "settlement": s.isoformat(), "clean_price": f"{c:.10f}", "yield": "",
             "true_yield": f"{y:.10f}"} for b, s, c, y in zip(bonds, sets, res.clean, ys) if np.isfinite(c)]
    write_csv(out / "quotes.csv", rows)
    print(f"wrote {len(bonds)} term sheets and {len(rows)} quotes to {out}")
    return 0


def cmd_verify(args) -> int:
    """Engine vs oracle: prices, risk and yields must agree to tight bounds."""
    rng = random.Random(args.seed)
    bonds, sets, ys = [], [], []
    pool = load_bonds(DEFAULTS["bonds"]) + random_bonds(args.n, seed=args.seed)
    for b in pool:
        s = max(date(2026, 7, 7), b.issue_date) if b.bond_id[:3] != "SYN" else random_settlement(rng, b)
        try:
            ref.cash_flows(b, s)
        except SettlementError:
            continue
        bonds.append(b); sets.append(s); ys.append(round(rng.uniform(0.0, 0.2), 6))
    t0 = time.perf_counter()
    res = eng.price_batch(bonds, sets, np.array(ys))
    back = eng.yield_batch(bonds, sets, res.clean)
    worst = {"dirty": 0.0, "modified_rel": 0.0, "yield": 0.0}
    for i, (b, s, y) in enumerate(zip(bonds, sets, ys)):
        r = ref.price(b, s, repr(y))
        worst["dirty"] = max(worst["dirty"], abs(res.dirty[i] - float(r.dirty)))
        worst["modified_rel"] = max(worst["modified_rel"], abs(res.modified[i] / float(r.modified) - 1))
        worst["yield"] = max(worst["yield"], abs(back.yield_[i] - y))
    limits = {"dirty": 1e-9, "modified_rel": 1e-10, "yield": 1e-10}
    ok = all(worst[k] <= limits[k] for k in limits)
    print(f"verified {len(bonds)} instruments against the 50-digit oracle in {time.perf_counter() - t0:.1f}s")
    for k in limits:
        print(f"  max |engine - oracle| {k:>13}: {worst[k]:.3e}   (limit {limits[k]:.0e})")
    print("PASS" if ok else "FAIL")
    return 0 if ok else 1


def cmd_bench(args) -> int:
    bench_mod.main(["--n", str(args.n), "--unique-bonds", str(args.unique_bonds)]
                   + (["--json", args.out] if args.out else []))
    return 0


def cmd_demo(args) -> int:
    out = Path(args.out)
    t0 = time.perf_counter()
    bonds = {b.bond_id: b for b in load_bonds(DEFAULTS["bonds"])}
    quotes = svc.load_quotes(DEFAULTS["quotes"])
    curve = load_curve(DEFAULTS["curve"])
    bids = dm.load_bids(DEFAULTS["bids"])
    settle_d = date(2026, 7, 7)

    def banner(t):
        print(f"\n{'=' * 100}\n {t}\n{'=' * 100}")

    banner("1. PRICING  (clean price -> yield & yield-to-worst, yield -> price; bad rows isolated)")
    rows = svc.price_quotes(bonds, quotes).rows
    print_table(rows, PRICE_COLS)
    write_csv(out / "prices.csv", rows)

    banner("2. CURVE ANALYTICS vs " + curve.name)
    arows = svc.analytics(bonds, quotes, curve)
    print_table(arows, [("bond_id", "bond", 20), ("yield", "yield", 9), ("z_spread_bp", "Z bp", 8),
                        ("g_spread_bp", "G bp", 8), ("effective_duration", "eff dur", 9),
                        ("pv01", "pv01", 9), ("error", "error", 30)])
    write_csv(out / "analytics.csv", arows)

    banner("3. CASH-FLOW SCHEDULE  MFI-1050-2029-QTR (long first stub, EOM, holiday rolls)")
    sched = svc.schedule_table(bonds["MFI-1050-2029-QTR"], settle_d)
    print_table(sched["periods"][:5] + sched["periods"][-2:],
                [("index", "#", 3), ("accrual_start", "start", 10), ("accrual_end", "end", 10),
                 ("payment_date", "pay", 10), ("regular", "reg", 5), ("coupon", "coupon", 10),
                 ("principal", "principal", 10)])
    write_csv(out / "schedule_MFI-1050-2029-QTR.csv", sched["periods"])

    banner("4. BOOK BUILDING  NBFC-925-2029: 400cr base + 100cr green shoe, max yield 9.60%")
    bb = svc.bookbuild(bids, 400, 100, 0.096, "YIELD_TIME", 1)
    for k in ("cutoff_yield", "total_allotted", "subscription", "weighted_avg_yield", "notes"):
        print(f"{k:>20}: {bb[k]}")
    write_json(out / "bookbuild.json", bb)

    banner("5. DEMAND ELASTICITY & CLEARING YIELDS  (log-log OLS, HC1 errors, parametric bands)")
    el = svc.elasticity_report(bonds["NBFC-925-2029"], settle_d, bids, [300, 500, 650], 2000, 0)
    f = el["fit"]
    print(f"elasticity {f['elasticity']:.2f}  (95% CI {f['ci95'][0]:.2f} .. {f['ci95'][1]:.2f}, R2 {f['r2']:.3f}, n {f['n']})")
    for c in el["clearing"]:
        print(f"  issue {c['size']:>4g}cr -> clears at {c['price']:.4f} = {c['yield']:.4%}  "
              f"(95% band {c['yield_ci95'][0]:.4%} .. {c['yield_ci95'][1]:.4%})")
    print(f"  model check: auction cut-off for 500cr was {bb['cutoff_yield']:.4%}")
    write_json(out / "elasticity.json", el)

    banner("6. ORACLE PARITY  (vectorised engine vs 50-digit Decimal reference)")
    rc = cmd_verify(argparse.Namespace(n=args.verify_n, seed=7))

    banner(f"7. THROUGHPUT  ({args.bench_n:,} instruments)")
    res = bench_mod.run(args.bench_n, max(1000, args.bench_n // 5), 7, latency_samples=300)
    write_json(out / "bench.json", res)
    tp = res["throughput_per_sec"]
    print(f"price_from_yield {tp['price_from_yield']:,.0f}/s   yield_from_price {tp['yield_from_price']:,.0f}/s   "
          f"single-request p50 {res['single_request_latency_us']['p50']:.0f}us")

    print(f"\ndemo finished in {time.perf_counter() - t0:.1f}s; reports in {out.resolve()}")
    return rc


def cmd_serve(args) -> int:
    import uvicorn          # optional dependency: only the API needs it
    uvicorn.run("bondengine.api:app", host=args.host, port=args.port, workers=args.workers,
                log_level=args.log_level, proxy_headers=True)
    return 0


# ------------------------------------------------------------------ parser
def _date(s: str) -> date:
    return date.fromisoformat(s)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="bondengine", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)

    def common(sp, quotes=False, curve=False):
        sp.add_argument("--bonds", default=str(DEFAULTS["bonds"]), help="term-sheet JSON array")
        if quotes:
            sp.add_argument("--quotes", default=str(DEFAULTS["quotes"]),
                            help="CSV: bond_id,settlement,clean_price,yield (one of price/yield per row)")
            sp.add_argument("--settle", type=_date, help="default settlement date for rows without one")
        if curve:
            sp.add_argument("--curve", default=str(DEFAULTS["curve"]), help="curve JSON (par or zero)")
        sp.add_argument("--out", help="write results to this file")

    common(s := sub.add_parser("price", help="price quotes"), quotes=True)
    s.set_defaults(fn=cmd_price)
    common(s := sub.add_parser("analytics", help="spreads, curve risk, scenarios"), quotes=True, curve=True)
    s.set_defaults(fn=cmd_analytics)

    common(s := sub.add_parser("schedule", help="cash-flow schedule"))
    s.add_argument("bond_id")
    s.add_argument("--settle", type=_date)
    s.set_defaults(fn=cmd_schedule)

    s = sub.add_parser("bookbuild", help="primary issue allotment")
    s.add_argument("--bids", default=str(DEFAULTS["bids"]))
    s.add_argument("--size", type=float, required=True)
    s.add_argument("--green-shoe", type=float, default=0.0)
    s.add_argument("--max-yield", type=float)
    s.add_argument("--rule", choices=["YIELD_TIME", "PRO_RATA"], default="YIELD_TIME")
    s.add_argument("--lot", type=float)
    s.add_argument("--out")
    s.set_defaults(fn=cmd_bookbuild)

    common(s := sub.add_parser("elasticity", help="demand elasticity + clearing yields"))
    s.add_argument("bond_id")
    s.add_argument("--settle", type=_date, required=True)
    s.add_argument("--bids", default=str(DEFAULTS["bids"]))
    s.add_argument("--sizes", default="300,500,650", help="comma-separated issue sizes")
    s.add_argument("--sims", type=int, default=2000)
    s.add_argument("--seed", type=int, default=0)
    s.set_defaults(fn=cmd_elasticity)

    s = sub.add_parser("generate", help="seeded synthetic stress dataset")
    s.add_argument("--n", type=int, default=10_000)
    s.add_argument("--seed", type=int, default=2026)
    s.add_argument("--out", default="out/generated")
    s.set_defaults(fn=cmd_generate)

    s = sub.add_parser("verify", help="engine vs oracle parity")
    s.add_argument("--n", type=int, default=200, help="random bonds in addition to the samples")
    s.add_argument("--seed", type=int, default=7)
    s.set_defaults(fn=cmd_verify)

    s = sub.add_parser("bench", help="benchmark")
    s.add_argument("--n", type=int, default=100_000)
    s.add_argument("--unique-bonds", type=int, default=20_000)
    s.add_argument("--out")
    s.set_defaults(fn=cmd_bench)

    s = sub.add_parser("demo", help="end-to-end run on sample data")
    s.add_argument("--out", default="out")
    s.add_argument("--bench-n", type=int, default=50_000)
    s.add_argument("--verify-n", type=int, default=150)
    s.set_defaults(fn=cmd_demo)

    s = sub.add_parser("serve", help="run the HTTP API (docs at /docs)")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8000)
    s.add_argument("--workers", type=int, default=1)
    s.add_argument("--log-level", default="info", choices=["critical", "error", "warning", "info", "debug"])
    s.set_defaults(fn=cmd_serve)
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.fn(args)
    except (svc.RequestError, ValueError, FileNotFoundError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
