"""Application service layer.

One place that turns *requests* (term sheets, quotes, curves, bid books) into
JSON-safe *results*.  The CLI and the HTTP API are thin adapters over these
functions, so the business logic exists exactly once.

Every function is batch-first and row-isolated: a bad quote produces a row
with an `error` message, never an exception for the whole request.
"""
from __future__ import annotations

import csv
import math
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Iterable, Sequence

import numpy as np

from . import demand as dm
from . import engine as eng
from . import spreads as sp
from .curve import ZeroCurve
from .schedule import SettlementError, build_schedule, settle
from .termsheet import Bond


class RequestError(ValueError):
    """A request that cannot be processed at all (as opposed to a bad row)."""


def _num(x):
    """JSON-safe number: NaN/inf -> None, numpy scalars -> Python."""
    if x is None:
        return None
    x = float(x)
    return x if math.isfinite(x) else None


def _col(a) -> list:
    """Vectorised `_num` over a whole column (one NumPy pass instead of a
    Python call per cell - this dominates large API responses otherwise)."""
    a = np.asarray(a, dtype=np.float64)
    finite = np.isfinite(a)
    out = a.tolist()
    if not finite.all():
        for i in np.flatnonzero(~finite).tolist():
            out[i] = None
    return out


@dataclass(frozen=True)
class Quote:
    bond_id: str
    settlement: date | None = None
    clean_price: float | None = None
    yield_: float | None = None


def parse_quote(d: dict, default_settlement: date | None = None) -> Quote:
    def opt_float(v):
        return None if v in (None, "") else float(v)
    s = d.get("settlement") or None
    try:
        return Quote(str(d["bond_id"]).strip(),
                     date.fromisoformat(s) if isinstance(s, str) else (s or default_settlement),
                     opt_float(d.get("clean_price")), opt_float(d.get("yield", d.get("yield_"))))
    except (KeyError, ValueError) as e:
        raise RequestError(f"malformed quote {d}: {e}") from e


def load_quotes(path: str | Path, default_settlement: date | None = None) -> list[Quote]:
    with Path(path).open(newline="", encoding="utf-8") as f:
        return [parse_quote(r, default_settlement) for r in csv.DictReader(f)]


# ------------------------------------------------------------------- pricing
@dataclass
class PricedBook:
    """Intermediate result shared by pricing and analytics."""
    rows: list[dict]
    bonds: list[Bond | None]
    settlements: list[date | None]
    clean: np.ndarray


def _validate(q: Quote, bonds: dict[str, Bond]) -> str | None:
    if q.bond_id not in bonds:
        return f"unknown bond_id {q.bond_id!r}"
    if q.settlement is None:
        return "settlement date missing"
    if (q.clean_price is None) == (q.yield_ is None):
        return "give exactly one of clean_price or yield"
    return None


def price_quotes(bonds: dict[str, Bond], quotes: Sequence[Quote]) -> PricedBook:
    n = len(quotes)
    rows: list[dict] = [{} for _ in range(n)]
    errors = [_validate(q, bonds) for q in quotes]
    by_price = [i for i in range(n) if errors[i] is None and quotes[i].clean_price is not None]
    by_yield = [i for i in range(n) if errors[i] is None and quotes[i].yield_ is not None]
    clean = np.full(n, np.nan)

    names = [("yield" if f == "yield_" else f) for f in eng.BatchResult.FIELDS]

    def fill(idx: list[int], res: eng.BatchResult, inp: str):
        cols = [_col(getattr(res, f)) for f in eng.BatchResult.FIELDS]
        for k, i in enumerate(idx):
            rows[i] = {"input": inp, **{n: c[k] for n, c in zip(names, cols)}, "error": res.errors[k]}
        clean[idx] = res.clean

    if by_price:
        res = eng.yield_batch([bonds[quotes[i].bond_id] for i in by_price],
                              [quotes[i].settlement for i in by_price],
                              np.array([quotes[i].clean_price for i in by_price]))
        fill(by_price, res, "price")
        ytw = eng.yield_to_worst_batch([bonds[quotes[i].bond_id] for i in by_price],
                                       [quotes[i].settlement for i in by_price],
                                       np.array([quotes[i].clean_price for i in by_price]))
        ytw_col = _col(ytw.yield_to_worst)
        for k, i in enumerate(by_price):
            rows[i]["yield_to_worst"] = ytw_col[k]
            rows[i]["workout_date"] = ytw.workout_date[k].isoformat() if ytw.workout_date[k] else None
            rows[i]["workout_kind"] = ytw.workout_kind[k]
    if by_yield:
        res = eng.price_batch([bonds[quotes[i].bond_id] for i in by_yield],
                              [quotes[i].settlement for i in by_yield],
                              np.array([quotes[i].yield_ for i in by_yield]))
        fill(by_yield, res, "yield")

    for i, q in enumerate(quotes):
        base = {"bond_id": q.bond_id, "settlement": q.settlement.isoformat() if q.settlement else None}
        rows[i] = {**base, **rows[i]}
        if errors[i]:
            rows[i]["error"] = errors[i]
        rows[i].setdefault("error", None)
    return PricedBook(rows, [bonds.get(q.bond_id) for q in quotes], [q.settlement for q in quotes], clean)


def analytics(bonds: dict[str, Bond], quotes: Sequence[Quote], curve: ZeroCurve,
              keys: Sequence[float] = sp.DEFAULT_KEYS) -> list[dict]:
    """Pricing + curve analytics (Z/G spread, effective duration/convexity,
    key-rate durations, scenario P&L) for every quote."""
    pb = price_quotes(bonds, quotes)
    ok = [i for i, r in enumerate(pb.rows) if r["error"] is None]
    if not ok:
        return pb.rows
    book = eng.build_book([pb.bonds[i] for i in ok], [pb.settlements[i] for i in ok])
    clean = pb.clean[ok]
    z = sp.z_spread(book, curve, clean)
    g = sp.g_spread(book, curve, np.array([pb.rows[i]["yield"] for i in ok], dtype=np.float64))
    risk = sp.curve_risk(book, curve, z.z_spread, keys)
    pnl = sp.scenario_pnl(book, curve, z.z_spread)
    scalars = {"z_spread_bp": _col(z.z_spread * 1e4), "g_spread_bp": _col(g * 1e4),
               "effective_duration": _col(risk.effective_duration),
               "effective_convexity": _col(risk.effective_convexity), "pv01": _col(risk.pv01)}
    krd_names = [f"{t:g}y" for t in risk.keys]
    krd_cols = [_col(risk.key_rate_durations[:, j]) for j in range(len(krd_names))]
    pnl_cols = {name: _col(v) for name, v in pnl.items()}
    for k, i in enumerate(ok):
        r = pb.rows[i]
        for name, c in scalars.items():
            r[name] = c[k]
        r["key_rate_durations"] = {n: col[k] for n, col in zip(krd_names, krd_cols)}
        r["scenario_pnl"] = {name: c[k] for name, c in pnl_cols.items()}
        if z.errors[k]:
            r["error"] = z.errors[k]
    return pb.rows


# ------------------------------------------------------------- bond details
def schedule_table(bond: Bond, settlement: date | None = None) -> dict:
    periods = build_schedule(bond)
    st = None
    if settlement is not None:
        try:
            st = settle(bond, settlement)
        except SettlementError as e:
            raise RequestError(str(e)) from e
    owned = {p.index for p in st.flows} if st else None
    return {
        "bond": bond.to_dict(),
        "settlement": settlement.isoformat() if settlement else None,
        "accrued": _num(st.accrued) if st else None,
        "ex_coupon": st.ex_coupon if st else None,
        "periods": [{
            "index": p.index, "accrual_start": p.accrual_start.isoformat(),
            "accrual_end": p.accrual_end.isoformat(), "payment_date": p.payment_date.isoformat(),
            "regular": p.is_regular, "outstanding": p.outstanding, "coupon": p.coupon,
            "principal": p.principal, "cash_flow": p.cash_flow,
            "receivable": (p.index in owned) if owned is not None else None,
        } for p in periods],
    }


def price_yield_profile(bond: Bond, settlement: date, y_min: float = 0.0, y_max: float = 0.20,
                        points: int = 81) -> dict:
    if points < 2 or points > 2001 or not y_min < y_max:
        raise RequestError("need 2..2001 points and y_min < y_max")
    book = eng.build_book([bond], [settlement])
    if not book.valid[0]:
        raise RequestError(book.errors[0])
    ys = np.linspace(y_min, y_max, points)
    res = eng.price_batch([bond] * points, [settlement] * points, ys)
    return {"bond_id": bond.bond_id, "settlement": settlement.isoformat(),
            "points": [{"yield": _num(y), "clean": _num(c), "modified": _num(m), "convexity": _num(cx)}
                       for y, c, m, cx in zip(ys, res.clean, res.modified, res.convexity)]}


# ----------------------------------------------------------- primary market
def bookbuild(bids: Sequence[dm.Bid], issue_size: float, green_shoe: float = 0.0,
              max_yield: float | None = None, rule: str = "YIELD_TIME", lot_size: float | None = None) -> dict:
    try:
        a = dm.book_build(bids, issue_size, green_shoe, max_yield, rule, lot_size)
    except dm.DemandError as e:
        raise RequestError(str(e)) from e
    ys, cum = dm.demand_schedule(bids)
    return {
        "rule": a.rule.value, "cutoff_yield": a.cutoff_yield, "issue_size": a.issue_size,
        "green_shoe": green_shoe, "total_allotted": a.total_allotted, "total_bids": a.total_bids,
        "eligible_demand": a.eligible_demand, "subscription": a.subscription,
        "fully_subscribed": a.fully_subscribed, "weighted_avg_yield": a.weighted_avg_yield, "notes": a.notes,
        "allotments": [{"bidder": b.bidder, "yield": b.yield_, "amount": b.amount, "time": b.time,
                        "allotted": float(x)} for b, x in zip(bids, a.allotted)],
        "demand_curve": [{"yield": float(y), "cumulative": float(c)} for y, c in zip(ys, cum)],
    }


def elasticity_report(bond: Bond, settlement: date, bids: Sequence[dm.Bid],
                      sizes: Iterable[float], n_sims: int = 2000, seed: int = 0) -> dict:
    try:
        p, q = dm.demand_points(bond, settlement, bids)
        fit = dm.fit_elasticity(p, q)
        mod = eng.price_batch([bond], [settlement], [float(np.median([b.yield_ for b in bids]))]).modified[0]
        quotes = []
        for s in sizes:
            c = dm.clearing_yield(bond, settlement, fit, float(s), n_sims, seed)
            quotes.append({"size": c.size, "price": c.price, "yield": c.yield_,
                           "yield_ci95": list(c.yield_ci95), "price_ci95": list(c.price_ci95)})
    except dm.DemandError as e:
        raise RequestError(str(e)) from e
    return {
        "bond_id": bond.bond_id, "settlement": settlement.isoformat(),
        "fit": {k: (list(v) if isinstance(v, tuple) else _num(v) if isinstance(v, float) else v)
                for k, v in fit.summary().items()},
        "demand_yield_semi_elasticity": _num(dm.demand_yield_semi_elasticity(fit.elasticity, mod)),
        "points": [{"price": float(a), "quantity": float(b)} for a, b in zip(p, q)],
        "clearing": quotes,
        "caveat": "points from a single book are cumulative and serially dependent; "
                  "standard errors are optimistic - pool several books for inference",
    }
