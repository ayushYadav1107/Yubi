"""High-precision reference pricer (the "oracle").

This module is intentionally slow and independent of the vectorised engine:

* discount exponents are derived from raw day counts as exact rationals
  (`fractions.Fraction`), never via floating point;
* all arithmetic runs in 50-significant-digit `decimal.Decimal`;
* the yield solver is a bracketed Newton iteration converging to 1e-30.

The production engine (`engine.py`) is tested for numerical parity against
this oracle, so a bug would have to be made twice, in two different number
systems, to go unnoticed.

Pricing formulation
-------------------
For a settlement date s with remaining cash flows CF_i:

    dirty(y) = sum_i CF_i * (1 + y/m) ** (-t_i)        clean = dirty - accrued

* STREET (ICMA) convention: m = compounding frequency, and t_i = (m/f) * n_i
  where n_i counts coupon periods from s to the (unadjusted) end of the
  accrual period paying CF_i: the remainder of the current period, plus 1 for
  every later regular period, plus the day-count measure of any later stub.
  Period fractions are measured on notional windows: actual days / window
  days, or for the 30/360 family 30/360 days / (360/f).
* SEBI_XIRR: m = 1 and t_i = actual days from s to the *payment* date / 365.
* Zero-coupon STREET bonds: t = year_fraction(s, maturity) * m.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal, localcontext
from fractions import Fraction

from .daycount import DayCount, day_count
from .schedule import (
    Period,
    PricingError,
    Settlement,
    SettlementError,
    q,
    quote_factor,
    settle,
    zero_coupon_day_count,
)
from .termsheet import Bond, YieldConvention

PREC = 50
TOL_YIELD = Decimal("1e-30")
MAX_ITER = 300


# ----------------------------------------------------------------- exact times
_THIRTY = (DayCount.THIRTY_360, DayCount.THIRTY_E_360)


def _periods_exact(bond: Bond, p: Period, a: date, b: date) -> Fraction:
    """Coupon periods between a and b inside p, as an exact rational.

    30/360 family: 30/360 days / (360 / f); otherwise actual days / window days.
    """
    total = Fraction(0)
    for ns, ne in p.notional:
        lo, hi = max(a, ns), min(b, ne)
        if hi > lo:
            if bond.day_count in _THIRTY:
                total += Fraction(day_count(bond.day_count, lo, hi) * bond.frequency, 360)
            else:
                total += Fraction((hi - lo).days, (ne - ns).days)
    return total


def _years_exact(dc: DayCount, a: date, b: date) -> Fraction:
    days = (b - a).days
    if dc == DayCount.ACT_360:
        return Fraction(days, 360)
    if dc in (DayCount.THIRTY_360, DayCount.THIRTY_E_360):
        return Fraction(day_count(dc, a, b), 360)
    if dc == DayCount.ACT_ACT_ISDA:
        total, cur = Fraction(0), a
        while cur.year < b.year:
            nxt = date(cur.year + 1, 1, 1)
            total += Fraction((nxt - cur).days, 366 if _leap(cur.year) else 365)
            cur = nxt
        return total + Fraction((b - cur).days, 366 if _leap(cur.year) else 365)
    return Fraction(days, 365)  # ACT/365F


def _leap(y: int) -> bool:
    return y % 4 == 0 and (y % 100 != 0 or y % 400 == 0)


@dataclass(frozen=True)
class RefCashFlows:
    settlement: Settlement
    m: int                                  # compounding periods per year
    times: tuple[Fraction, ...]             # exponent t_i, in compounding periods
    amounts: tuple[Decimal, ...]            # CF_i per 100 original face
    accrued: Decimal


def cash_flows(bond: Bond, settlement_date: date, workout_date: date | None = None,
               workout_price: float | None = None) -> RefCashFlows:
    st = settle(bond, settlement_date, workout_date, workout_price)
    s = settlement_date
    if bond.yield_convention == YieldConvention.SEBI_XIRR:
        m = 1
        times = [Fraction(max(0, (p.payment_date - s).days), 365) for p in st.flows]
    elif bond.frequency == 0:
        m = bond.compounding_frequency
        times = [_years_exact(zero_coupon_day_count(bond), s, p.accrual_end) * m for p in st.flows]
    else:
        m, f = bond.compounding_frequency, bond.frequency
        # remainder of the current period, then exactly 1 per later regular
        # period, and the day-count measure of any later stub
        acc = _periods_exact(bond, st.current, s, st.current.accrual_end)
        times = []
        for p in st.flows:
            if p.index != st.current.index:
                acc += 1 if p.is_regular else _periods_exact(bond, p, p.accrual_start, p.accrual_end)
            times.append(acc * Fraction(m, f))
    factor = quote_factor(bond, st)
    if factor == 1.0:
        amounts = tuple(Decimal(repr(p.cash_flow)) for p in st.flows)
        accrued = Decimal(repr(st.accrued))
    else:  # per 100 outstanding: exact rescale of cash, accrued re-quantized like the engine
        fd = Decimal(repr(st.flows[0].outstanding)) / 100
        amounts = tuple(Decimal(repr(p.cash_flow)) / fd for p in st.flows)
        accrued = Decimal(repr(q(st.accrued / factor)))
    return RefCashFlows(st, m, tuple(times), amounts, accrued)


# --------------------------------------------------------------------- pricing
def _dec(x) -> Decimal:
    return x if isinstance(x, Decimal) else Decimal(repr(x) if isinstance(x, float) else str(x))


def _pv(cf: RefCashFlows, y: Decimal) -> tuple[Decimal, Decimal, Decimal]:
    """(PV, dPV/dy, d2PV/dy2) at yield y."""
    m = Decimal(cf.m)
    base = 1 + y / m
    if base <= 0:
        raise PricingError(f"yield {y} is at or below -{cf.m} (compounding base <= 0)")
    pv = d1 = d2 = Decimal(0)
    for t, a in zip(cf.times, cf.amounts):
        td = Decimal(t.numerator) / Decimal(t.denominator)
        df = base ** (-td)
        pv += a * df
        d1 -= a * td * df / base / m
        d2 += a * td * (td + 1) * df / (base * base) / (m * m)
    return pv, d1, d2


@dataclass(frozen=True)
class RefPrice:
    dirty: Decimal
    clean: Decimal
    accrued: Decimal
    yield_: Decimal
    macaulay: Decimal       # years
    modified: Decimal       # per unit yield
    convexity: Decimal
    dv01: Decimal           # price change per 1bp, per 100 face


def price(bond: Bond, settlement_date: date, y, workout_date: date | None = None,
          workout_price: float | None = None) -> RefPrice:
    """Price and risk at a given yield (decimal, e.g. 0.0718)."""
    with localcontext() as ctx:
        ctx.prec = PREC
        y = _dec(y)
        cf = cash_flows(bond, settlement_date, workout_date, workout_price)
        pv, d1, d2 = _pv(cf, y)
        if pv <= 0:
            raise PricingError("non-positive present value")
        m = Decimal(cf.m)
        modified = -d1 / pv
        macaulay = modified * (1 + y / m)
        return RefPrice(pv, pv - cf.accrued, cf.accrued, y, macaulay, modified, d2 / pv,
                        -d1 / Decimal(10000))


def yield_from_price(bond: Bond, settlement_date: date, clean_price, workout_date: date | None = None,
                     workout_price: float | None = None) -> Decimal:
    """Solve dirty(y) = clean + accrued with a bracketed Newton iteration."""
    with localcontext() as ctx:
        ctx.prec = PREC
        cf = cash_flows(bond, settlement_date, workout_date, workout_price)
        target = _dec(clean_price) + cf.accrued
        if target <= 0:
            raise PricingError(f"dirty price {target} must be positive")
        if all(t == 0 for t in cf.times):
            raise PricingError("all cash flows settle today; yield is undefined")
        m = Decimal(cf.m)
        lo, hi = -m + m * Decimal("1e-6"), Decimal(1)
        while _pv(cf, hi)[0] > target:
            hi *= 2
            if hi > 10 ** 6:
                raise PricingError(f"price {clean_price} implies a yield above 1e6")
        if _pv(cf, lo)[0] < target:
            raise PricingError(f"price {clean_price} implies a yield below -{cf.m}")
        y = Decimal(repr(bond.coupon_rate)) if lo < Decimal(repr(bond.coupon_rate)) < hi else (lo + hi) / 2
        for _ in range(MAX_ITER):
            pv, d1, _ = _pv(cf, y)
            f = pv - target
            if f > 0:
                lo = y
            else:
                hi = y
            if f == 0 or hi - lo < TOL_YIELD:
                return y
            step = y - f / d1
            y_new = step if lo < step < hi else (lo + hi) / 2
            if abs(y_new - y) < TOL_YIELD:
                return y_new
            y = y_new
        raise PricingError("yield solver did not converge")  # pragma: no cover


@dataclass(frozen=True)
class Workout:
    yield_: Decimal
    date: date
    price: Decimal          # redemption price per 100 at the workout
    kind: str               # "CALL" or "MATURITY"


def workouts(bond: Bond, settlement_date: date, clean_price) -> list[Workout]:
    """Yield to every exercisable call date and to maturity."""
    out = []
    for c in bond.calls:
        if c.date <= settlement_date:
            continue
        try:
            y = yield_from_price(bond, settlement_date, clean_price, c.date, c.price)
        except SettlementError:
            continue  # call falls inside the buyer's record-date window
        out.append(Workout(y, c.date, _dec(c.price), "CALL"))
    y = yield_from_price(bond, settlement_date, clean_price)
    out.append(Workout(y, bond.maturity_date, _dec(bond.redemption_price), "MATURITY"))
    return out


def yield_to_worst(bond: Bond, settlement_date: date, clean_price) -> Workout:
    """Lowest yield across all workouts (the issuer exercises against the holder)."""
    return min(workouts(bond, settlement_date, clean_price), key=lambda w: (w.yield_, w.date))
