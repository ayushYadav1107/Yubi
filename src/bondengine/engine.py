"""Vectorised batch pricing engine (production path).

Architecture
------------
1. **Flatten.**  Each instrument (bond, settlement, optional workout) is turned
   into two small float64 arrays: discount exponents `t_i` (in compounding
   periods) and cash amounts `CF_i`.  This step is memoised per
   (bond, settlement, workout), so re-pricing a book on new market data costs
   only the numeric phase.
2. **Concatenate** all instruments into one "cash-flow book": flat arrays
   `t`, `amount`, `owner` (row index of the instrument owning each flow).
3. **Numeric phase** is pure NumPy: `base**-t` over all flows at once and
   per-instrument sums with `np.bincount(owner, weights)`.

Determinism
-----------
`np.bincount` accumulates each bin sequentially in array order, so an
instrument's PV depends only on its own flows, in schedule order.  Results are
therefore bit-identical whether a bond is priced alone, inside a batch of
100 000, or with the batch shuffled (all verified by tests).

Robustness
----------
A bad row (settlement after maturity, non-positive price, ...) never fails the
batch: it yields NaN outputs and an error message in `errors[row]`.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from functools import lru_cache
from typing import Sequence

import numpy as np


from .daycount import year_fraction
from .schedule import (
    PricingError,
    SettlementError,
    build_schedule,
    periods_between,
    q,
    quote_factor,
    settle,
    zero_coupon_day_count,
)
from .termsheet import Bond, TermSheetError, YieldConvention

# Solver settings
PRICE_TOL = 1e-11          # |PV - target| per 100 face
YIELD_TOL = 1e-15          # bracket width
MAX_ITER = 100
LO_MARGIN = 1e-6           # lower yield bound = -m * (1 - LO_MARGIN)


# ---------------------------------------------------------------- flattening
@dataclass(frozen=True)
class ScheduleArrays:
    """A schedule as arrays, computed once per (bond, workout).

    cum[k] = coupon periods from the end of period 0 to the end of period k
             (1 per regular period, day-count measure for stubs), so the
             STREET exponent of period k seen from a settlement in period j is
             rem_j + cum[k] - cum[j].
    """
    cum: np.ndarray
    cash: np.ndarray
    pay_ordinal: np.ndarray


def _readonly(*arrays: np.ndarray) -> None:
    for a in arrays:
        a.flags.writeable = False


# ponytail: schedules are generated in-process (~12 us per coupon period) and
# memoised; a cold start over the whole market (~20k bonds) takes ~25 s.
# At 10x universe size, precompute ScheduleArrays when a bond is onboarded
# and persist them (npz / Arrow) so pricing processes start warm.
@lru_cache(maxsize=65536)
def schedule_arrays(bond: Bond, workout_date: date | None = None,
                    workout_price: float | None = None) -> ScheduleArrays:
    periods = build_schedule(bond, workout_date, workout_price)
    lengths = [0.0] + [1.0 if p.is_regular else periods_between(bond, p, p.accrual_start, p.accrual_end)
                       for p in periods[1:]] if bond.frequency else [0.0]
    cum = np.cumsum(np.array(lengths, dtype=np.float64))
    cash = np.array([p.cash_flow for p in periods], dtype=np.float64)
    pay = np.array([p.payment_date.toordinal() for p in periods], dtype=np.int64)
    _readonly(cum, cash, pay)
    return ScheduleArrays(cum, cash, pay)


@dataclass(frozen=True)
class InstrumentFlows:
    times: np.ndarray        # yield exponents in compounding periods (read-only)
    amounts: np.ndarray      # per 100 face in the bond's quote basis (read-only)
    tau: np.ndarray          # ACT/365F years to each *payment* date (curve time)
    accrued: float           # in the bond's quote basis
    m: int                   # compounding periods per year
    ex_coupon: bool
    factor: float            # quote-basis divisor (1.0 = per original face)


@lru_cache(maxsize=262144)
def instrument_flows(bond: Bond, settlement: date, workout_date: date | None = None,
                     workout_price: float | None = None) -> InstrumentFlows:
    """Float implementation of the STREET / SEBI_XIRR time spec (see reference.py)."""
    st = settle(bond, settlement, workout_date, workout_price)
    sa = schedule_arrays(bond, workout_date, workout_price)
    j = st.current.index
    k0 = j + 1 if st.ex_coupon else j
    if bond.yield_convention == YieldConvention.SEBI_XIRR:
        m = 1
        times = np.maximum(sa.pay_ordinal[k0:] - settlement.toordinal(), 0) / 365.0
    elif bond.frequency == 0:
        m = bond.compounding_frequency
        times = np.array([year_fraction(zero_coupon_day_count(bond), settlement, st.current.accrual_end) * m])
    else:
        m, f = bond.compounding_frequency, bond.frequency
        rem = periods_between(bond, st.current, settlement, st.current.accrual_end)
        times = (rem + (sa.cum[k0:] - sa.cum[j])) * m / f
    amounts, accrued = sa.cash[k0:], st.accrued
    factor = quote_factor(bond, st)
    if factor != 1.0:
        amounts, accrued = amounts / factor, q(accrued / factor)
    tau = (sa.pay_ordinal[k0:] - settlement.toordinal()) / 365.0
    _readonly(times, amounts, tau)
    return InstrumentFlows(times, amounts, tau, accrued, m, st.ex_coupon, factor)


@dataclass
class Book:
    """Flattened cash-flow book for N instruments (flows grouped by owner, in order)."""
    n: int
    t: np.ndarray
    amount: np.ndarray
    owner: np.ndarray
    tau: np.ndarray          # ACT/365F years to payment (curve time) per flow
    m: np.ndarray            # [N] compounding frequency (float for broadcasting)
    accrued: np.ndarray      # [N]
    coupon: np.ndarray       # [N] coupon rate
    t_last: np.ndarray       # [N] exponent of the last flow (for the solver's first guess)
    valid: np.ndarray        # [N] bool
    errors: list[str | None] = field(default_factory=list)


def build_book(bonds: Sequence[Bond], settlements: Sequence[date],
               workout_dates: Sequence[date | None] | None = None,
               workout_prices: Sequence[float | None] | None = None) -> Book:
    n = len(bonds)
    if len(settlements) != n:
        raise ValueError("bonds and settlements must have the same length")
    wd = workout_dates or [None] * n
    wp = workout_prices or [None] * n
    ts, amts, taus, counts, rows = [], [], [], [], []
    m = np.ones(n)
    accrued = np.full(n, np.nan)
    coupon = np.zeros(n)
    t_last = np.ones(n)
    valid = np.zeros(n, dtype=bool)
    errors: list[str | None] = [None] * n
    for i in range(n):
        try:
            fl = instrument_flows(bonds[i], settlements[i], wd[i], wp[i])
        except (SettlementError, TermSheetError, PricingError) as e:
            errors[i] = str(e)
            continue
        if fl.times.size == 0 or fl.times[-1] <= 0:      # exponents are non-decreasing
            errors[i] = f"{bonds[i].bond_id}: no future cash flows"
            continue
        ts.append(fl.times)
        amts.append(fl.amounts)
        taus.append(fl.tau)
        counts.append(fl.times.size)
        rows.append(i)
        m[i], accrued[i], coupon[i], t_last[i], valid[i] = fl.m, fl.accrued, bonds[i].coupon_rate, fl.times[-1], True
    if ts:
        t, amount, tau = np.concatenate(ts), np.concatenate(amts), np.concatenate(taus)
        owner = np.repeat(np.array(rows, dtype=np.int64), counts)
    else:
        t, amount, tau, owner = np.empty(0), np.empty(0), np.empty(0), np.empty(0, dtype=np.int64)
    return Book(n, t, amount, owner, tau, m, accrued, coupon, t_last, valid, errors)


# ------------------------------------------------------------- numeric phase
def _pv_arrays(t, amount, owner, n, m, y, order: int = 1):
    """Per-instrument PV and yield derivatives.

    With base_j = 1 + y_j/m_j and L_j = log1p(y_j/m_j) per instrument j:
        PV_j   = sum_i CF_i exp(-t_i L_j)
        dPV_j  = -S1_j / (m_j base_j),           S1_j = sum_i CF_i t_i DF_i
        d2PV_j =  S2_j / (m_j base_j)^2,         S2_j = sum_i CF_i t_i (t_i + 1) DF_i
    One log per *instrument*, one exp per *flow*, and the per-instrument
    factors are applied after the reduction instead of per flow.
    """
    x = y / m
    base = 1.0 + x
    df = np.exp(-t * np.log1p(x)[owner])
    w = amount * df

    def total(weights):  # bincount returns int64 for an empty book; force float64
        return np.bincount(owner, weights=weights, minlength=n).astype(np.float64, copy=False)

    pv = total(w)
    wt = w * t
    mb = m * base
    d1 = -total(wt) / mb
    if order == 1:
        return pv, d1
    return pv, d1, total(wt * (t + 1.0)) / (mb * mb)


def _subset(book: Book, rows: np.ndarray):
    """Flows of `rows` only, with owners renumbered 0..len(rows)-1 (order kept)."""
    if rows.size == book.n:
        return book.t, book.amount, book.owner
    mask = np.zeros(book.n, dtype=bool)
    mask[rows] = True
    fm = mask[book.owner]
    local = np.cumsum(mask) - 1
    return book.t[fm], book.amount[fm], local[book.owner[fm]]


@dataclass
class BatchResult:
    dirty: np.ndarray
    clean: np.ndarray
    accrued: np.ndarray
    yield_: np.ndarray
    macaulay: np.ndarray
    modified: np.ndarray
    convexity: np.ndarray
    dv01: np.ndarray
    errors: list[str | None]
    iterations: int = 0

    FIELDS = ("dirty", "clean", "accrued", "yield_", "macaulay", "modified", "convexity", "dv01")

    def row(self, i: int) -> dict:
        out = {k: float(getattr(self, k)[i]) for k in self.FIELDS}
        out["error"] = self.errors[i]
        return out


def _risk(book: Book, y: np.ndarray, errors: list[str | None], valid: np.ndarray,
          iterations: int = 0) -> BatchResult:
    errors = list(errors)
    with np.errstate(invalid="ignore", divide="ignore", over="ignore"):
        bad = ~valid | ~np.isfinite(y) | (y <= -book.m)
        ys = np.where(bad, 0.0, y)
        pv, d1, d2 = _pv_arrays(book.t, book.amount, book.owner, book.n, book.m, ys, order=2)
        modified = -d1 / pv
        out = BatchResult(
            dirty=pv, clean=pv - book.accrued, accrued=book.accrued.copy(), yield_=y.astype(np.float64),
            macaulay=modified * (1.0 + ys / book.m), modified=modified, convexity=d2 / pv,
            dv01=-d1 / 1e4, errors=errors, iterations=iterations)
    for name in BatchResult.FIELDS:
        getattr(out, name)[bad] = np.nan
    for i in np.flatnonzero(bad & valid):
        errors[i] = errors[i] or f"yield {y[i]} is at or below -{int(book.m[i])}"
    return out


def price_from_yield(book: Book, yields) -> BatchResult:
    y = np.broadcast_to(np.asarray(yields, dtype=np.float64), (book.n,)).copy()
    return _risk(book, y, book.errors, book.valid)


def yield_from_price(book: Book, clean_prices) -> BatchResult:
    """Vectorised safeguarded Newton.

    Each instrument keeps a bracket [lo, hi] with PV(lo) >= target >= PV(hi).
    A Newton step leaving the bracket is replaced by bisection, so convergence
    is guaranteed (PV is strictly decreasing in y for positive cash flows).

    Active-set compaction: iterations run on a *working set* of rows; when at
    most half of them are still unconverged the flow arrays are re-sliced to
    the survivors, so late iterations touch only the hard instruments.
    Per-instrument arithmetic is unchanged by compaction (flows stay in
    order), preserving bit-level determinism.
    """
    n = book.n
    clean = np.broadcast_to(np.asarray(clean_prices, dtype=np.float64), (n,))
    target = clean + book.accrued
    errors = list(book.errors)
    ok = book.valid & np.isfinite(target) & (target > 0)
    for i in np.flatnonzero(book.valid & ~ok):
        errors[i] = f"dirty price {target[i]} must be positive"

    lo = -book.m * (1.0 - LO_MARGIN)
    hi = np.ones(n)
    y = np.full(n, np.nan)
    rows = np.flatnonzero(ok)
    it = 0
    with np.errstate(over="ignore", invalid="ignore", divide="ignore"):
        if rows.size:
            T, A, O = _subset(book, rows)
            m_r, tg = book.m[rows], target[rows]
            # bracket: expand hi until PV(hi) <= target (rare beyond hi = 100%)
            pv_hi = _pv_arrays(T, A, O, rows.size, m_r, hi[rows])[0]
            for _ in range(25):
                need = pv_hi > tg
                if not need.any():
                    break
                hi[rows[need]] *= 2.0
                pv_hi = _pv_arrays(T, A, O, rows.size, m_r, hi[rows])[0]
            pv_lo = _pv_arrays(T, A, O, rows.size, m_r, lo[rows])[0]
            bad_hi, bad_lo = pv_hi > tg, ~(pv_lo >= tg)
            for i in rows[bad_hi]:
                errors[i] = f"price {clean[i]} implies a yield above {hi[i]}"
            for i in rows[bad_lo & ~bad_hi]:
                errors[i] = f"price {clean[i]} implies a yield below -{int(book.m[i])}"
            ok[rows[bad_hi | bad_lo]] = False

        work = np.flatnonzero(ok)
        if work.size:
            # first guess: approximate yield (C + (F - P)/n) / ((F + P)/2), annualised
            years = np.maximum(book.t_last[work] / book.m[work], 1e-6)
            p = clean[work]
            g = (book.coupon[work] * 100.0 + (100.0 - p) / years) / ((100.0 + p) / 2.0)
            y[work] = np.where((g > lo[work]) & (g < hi[work]), g, 0.5 * (lo[work] + hi[work]))
            T, A, O = _subset(book, work)
            act = np.ones(work.size, dtype=bool)
            while act.any() and it < MAX_ITER:
                it += 1
                yw, lw, hw = y[work], lo[work], hi[work]
                pv, d1 = _pv_arrays(T, A, O, work.size, book.m[work], yw)
                f = pv - target[work]
                lw = np.where(act & (f > 0), yw, lw)
                hw = np.where(act & (f <= 0), yw, hw)
                step = yw - f / d1
                inside = (step > lw) & (step < hw) & np.isfinite(step)
                y_new = np.where(inside, step, 0.5 * (lw + hw))
                conv = np.abs(f) <= PRICE_TOL
                done = conv | (hw - lw <= YIELD_TOL) | (np.abs(y_new - yw) <= YIELD_TOL)
                y[work] = np.where(act, np.where(conv, yw, y_new), yw)
                lo[work], hi[work] = lw, hw
                act &= ~done
                n_act = int(act.sum())
                if 0 < n_act <= work.size // 2:          # compact the working set
                    work = work[act]
                    T, A, O = _subset(book, work)
                    act = np.ones(work.size, dtype=bool)
            for i in work[act]:
                errors[i] = "yield solver did not converge"  # pragma: no cover
                ok[i] = False
    y[~ok] = np.nan
    return _risk(book, y, errors, ok, iterations=it)



# ------------------------------------------------------------ convenience API
def price_batch(bonds: Sequence[Bond], settlements: Sequence[date], yields) -> BatchResult:
    return price_from_yield(build_book(bonds, settlements), yields)


def yield_batch(bonds: Sequence[Bond], settlements: Sequence[date], clean_prices) -> BatchResult:
    return yield_from_price(build_book(bonds, settlements), clean_prices)


@dataclass
class WorstResult:
    yield_to_worst: np.ndarray
    workout_date: list[date | None]
    workout_kind: list[str | None]
    yield_to_maturity: np.ndarray
    errors: list[str | None]


def yield_to_worst_batch(bonds: Sequence[Bond], settlements: Sequence[date], clean_prices) -> WorstResult:
    """Expand every instrument into one row per exercisable call plus maturity,
    solve all rows in a single vectorised pass, then take the per-instrument min."""
    clean = np.broadcast_to(np.asarray(clean_prices, dtype=np.float64), (len(bonds),))
    rows_b, rows_s, rows_wd, rows_wp, rows_px, parent, kind = [], [], [], [], [], [], []
    for i, (b, s) in enumerate(zip(bonds, settlements)):
        for c in b.calls:
            if c.date > s:
                rows_b.append(b); rows_s.append(s); rows_wd.append(c.date); rows_wp.append(c.price)
                rows_px.append(clean[i]); parent.append(i); kind.append("CALL")
        rows_b.append(b); rows_s.append(s); rows_wd.append(None); rows_wp.append(None)
        rows_px.append(clean[i]); parent.append(i); kind.append("MATURITY")
    res = yield_from_price(build_book(rows_b, rows_s, rows_wd, rows_wp), np.array(rows_px))

    n = len(bonds)
    ytw = np.full(n, np.nan)
    ytm = np.full(n, np.nan)
    wdate: list[date | None] = [None] * n
    wkind: list[str | None] = [None] * n
    errors: list[str | None] = [None] * n
    for r, i in enumerate(parent):
        y = res.yield_[r]
        if kind[r] == "MATURITY":
            ytm[i] = y
            if np.isnan(y):
                errors[i] = res.errors[r]
        if np.isnan(y):
            continue  # e.g. call inside the buyer's record-date window
        d = rows_wd[r] or bonds[i].maturity_date
        if np.isnan(ytw[i]) or y < ytw[i] or (y == ytw[i] and d < wdate[i]):
            ytw[i], wdate[i], wkind[i] = y, d, kind[r]
    for i in range(n):
        if errors[i]:
            ytw[i], wdate[i], wkind[i] = np.nan, None, None
    return WorstResult(ytw, wdate, wkind, ytm, errors)
