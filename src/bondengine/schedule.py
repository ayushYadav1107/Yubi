"""Cash-flow schedule generation and settlement-date accrual.

Design notes
------------
* Coupon dates live on a *grid* `g(k) = anchor + k * months_per_period`
  computed directly from the anchor (never by repeated stepping) so the
  day-of-month cannot drift (31 -> 28 -> 28 ...).  The end-of-month rule
  pins every grid date to month-end when the anchor is a month-end.
* Accrual periods use **unadjusted** dates; payment dates are rolled with the
  bond's business-day convention.  This is the SEBI rule for coupons (paid on
  the next working day, amount unchanged).  If `redemption_accrual_adjusted`
  is set, the final period accrues only up to the rolled redemption date
  (SEBI rule for redemption on a holiday).
* Every period carries its *notional* (reference) sub-periods taken from the
  grid.  Regular periods have exactly one; short stubs have one that is longer
  than the stub; long stubs have two or more.  ACT/ACT ICMA accrual and the
  street-yield period count are both derived from these windows.
"""
from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass
from datetime import date, timedelta
from functools import lru_cache
from typing import Callable

from .calendar import get_calendar
from .daycount import FIXED_REGULAR_COUPON, NEEDS_REFERENCE, DayCount, day_count, year_fraction
from .termsheet import Bond, Stub, TermSheetError


class SettlementError(ValueError):
    """Raised when a settlement date is not valid for the bond."""


class PricingError(ValueError):
    """Raised when a price or yield cannot be computed (e.g. non-positive price)."""


def zero_coupon_day_count(bond: Bond) -> DayCount:
    """Day count used for the time-to-maturity of a zero-coupon bond under the
    STREET convention.  Conventions that need a coupon reference period
    (ICMA, SEBI) have none for a zero, so ACT/365F is used instead."""
    return DayCount.ACT_365F if bond.day_count in NEEDS_REFERENCE else bond.day_count


# Cash amounts (per 100 face) are quantized to 1e-10 so that binary floating
# point noise never leaks into cash flows: 0.07 * 100 / 2 is 3.5000000000000004
# in IEEE-754 but must be exactly 3.5.  1e-10 per 100 face = 1e-5 rupee on a
# 1-crore face, far below any settlement rounding.
AMOUNT_DECIMALS = 10


def q(x: float) -> float:
    """Quantize a cash amount; also normalises -0.0 to 0.0."""
    return round(x, AMOUNT_DECIMALS) + 0.0


# --------------------------------------------------------------------------- dates
_DAYS = (31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)


def _days_in_month(y: int, m: int) -> int:
    # calendar.monthrange also computes a weekday we never need (2x slower)
    if m == 2 and y % 4 == 0 and (y % 100 != 0 or y % 400 == 0):
        return 29
    return _DAYS[m - 1]


def is_month_end(d: date) -> bool:
    return d.day == _days_in_month(d.year, d.month)


def add_months(d: date, n: int, eom: bool = False) -> date:
    """Shift by n months, clamping the day; with eom=True land on month-end."""
    y, m = divmod(d.month - 1 + n, 12)
    y, m = d.year + y, m + 1
    last = _days_in_month(y, m)
    return date(y, m, last if eom else min(d.day, last))


def _grid(anchor: date, months: int, eom_rule: bool) -> Callable[[int], date]:
    """Memoised coupon grid g(k) = anchor + k*months (each k computed once)."""
    eom = eom_rule and is_month_end(anchor)
    memo: dict[int, date] = {}

    def g(k: int) -> date:
        d = memo.get(k)
        if d is None:
            d = memo[k] = add_months(anchor, k * months, eom)
        return d
    return g


# ------------------------------------------------------------------------- periods
@dataclass(frozen=True)
class Period:
    index: int
    accrual_start: date
    accrual_end: date
    payment_date: date
    notional: tuple[tuple[date, date], ...]  # reference windows (ICMA)
    is_regular: bool
    outstanding: float      # face outstanding during the period, per 100 original
    coupon: float           # coupon paid at payment_date, per 100 original
    principal: float        # principal paid at payment_date, per 100 original

    @property
    def cash_flow(self) -> float:
        return self.coupon + self.principal


def _lower_notionals(g: Callable[[int], date], k_end: int, start: date) -> tuple[tuple[date, date], ...]:
    """Grid windows ending at g(k_end) and walking back until they cover `start`."""
    out, j = [], k_end
    while True:
        out.append((g(j - 1), g(j)))
        if g(j - 1) <= start:
            return tuple(reversed(out))
        j -= 1


def _upper_notionals(g: Callable[[int], date], k_start: int, end: date) -> tuple[tuple[date, date], ...]:
    """Grid windows starting at g(k_start) and walking forward until they cover `end`."""
    out, j = [], k_start
    while True:
        out.append((g(j), g(j + 1)))
        if g(j + 1) >= end:
            return tuple(out)
        j += 1


def _raw_periods(bond: Bond) -> list[tuple[date, date, tuple, bool]]:
    """(start, end, notionals, is_regular) for every coupon period, unadjusted."""
    issue, mat = bond.issue_date, bond.maturity_date
    if bond.frequency == 0:
        return [(issue, mat, ((issue, mat),), True)]

    m, first, pen = bond.months_per_period, bond.first_coupon_date, bond.penultimate_coupon_date
    backward = pen is not None or (first is None and bond.stub in (Stub.SHORT_FIRST, Stub.LONG_FIRST))
    periods: list[tuple[date, date, tuple, bool]] = []

    if backward:
        anchor, floor = pen or mat, first or issue
        g = _grid(anchor, m, bond.end_of_month)
        k = 0
        ks: list[int] = []
        while g(k) > floor:
            ks.append(k)
            k -= 1
        ks.reverse()
        if first is not None:
            if g(k) != first:
                raise TermSheetError(f"{bond.bond_id}: first_coupon_date {first} is not on the "
                                     f"coupon grid anchored at {anchor}")
            ks.insert(0, k)
        elif bond.stub == Stub.LONG_FIRST and g(ks[0] - 1) != issue and len(ks) > 1:
            ks.pop(0)  # merge the short front stub into a long first period

        k0 = ks[0]
        periods.append((issue, g(k0), _lower_notionals(g, k0, issue), g(k0 - 1) == issue))
        for a, b in zip(ks, ks[1:]):
            periods.append((g(a), g(b), ((g(a), g(b)),), True))
        if pen is not None:
            gp = _grid(pen, m, bond.end_of_month)
            periods.append((pen, mat, _upper_notionals(gp, 0, mat), gp(1) == mat))
        return periods

    # forward generation from the first coupon date (or the issue date)
    anchor = first or issue
    g = _grid(anchor, m, bond.end_of_month)
    k = 0 if first is not None else 1
    ks = []
    while g(k) < mat:
        ks.append(k)
        k += 1
    if bond.stub == Stub.LONG_LAST and g(k) != mat and ks and not (first is not None and ks == [0]):
        ks.pop()  # merge the short back stub into a long last period

    prev_d, prev_k = issue, 0
    if first is not None:
        periods.append((issue, first, _lower_notionals(g, 0, issue), g(-1) == issue))
        ks = ks[1:]
        prev_d = first
    for kk in ks:
        periods.append((prev_d, g(kk), ((g(kk - 1), g(kk)),), g(kk - 1) == prev_d))
        prev_d, prev_k = g(kk), kk
    periods.append((prev_d, mat, _upper_notionals(g, prev_k, mat), g(prev_k + 1) == mat))
    return periods


def _icma_fraction(notional, a: date, b: date, freq: int) -> float:
    total = 0.0
    for ns, ne in notional:
        lo, hi = max(a, ns), min(b, ne)
        if hi > lo:
            total += (hi - lo).days / (freq * (ne - ns).days)
    return total


def _accrual(bond: Bond, notional, period_start: date, period_end: date, a: date, b: date) -> float:
    if bond.day_count == DayCount.ACT_ACT_ICMA:
        return _icma_fraction(notional, a, b, bond.frequency or 1)
    if bond.day_count == DayCount.ACT_ACT_SEBI:
        return year_fraction(DayCount.ACT_ACT_SEBI, a, b, period_start, period_end)
    return year_fraction(bond.day_count, a, b)


def accrual_fraction(bond: Bond, p: Period, a: date, b: date) -> float:
    """Year fraction accrued from a to b inside period p under the bond's day count."""
    return _accrual(bond, p.notional, p.accrual_start, p.accrual_end, a, b)


THIRTY_FAMILY = frozenset({DayCount.THIRTY_360, DayCount.THIRTY_E_360})


def periods_between(bond: Bond, p: Period, a: date, b: date) -> float:
    """Coupon periods from a to b inside p, measured on p's notional windows.

    STREET-yield time spec (shared with the exact oracle in reference.py):
      * 30/360 family: 30/360 days in each window overlap / (360 / f)
      * all others:    actual days in each window overlap / actual days in window
    """
    f = bond.frequency
    total = 0.0
    for ns, ne in p.notional:
        lo, hi = max(a, ns), min(b, ne)
        if hi > lo:
            if bond.day_count in THIRTY_FAMILY:
                total += day_count(bond.day_count, lo, hi) * f / 360.0
            else:
                total += (hi - lo).days / (ne - ns).days
    return total


def _coupon(bond: Bond, notional, start: date, end: date, regular: bool, outstanding: float) -> float:
    if bond.coupon_rate == 0.0:
        return 0.0
    if regular and bond.day_count in FIXED_REGULAR_COUPON:
        return bond.coupon_rate * outstanding / bond.frequency
    return bond.coupon_rate * outstanding * _accrual(bond, notional, start, end, start, end)


@lru_cache(maxsize=65536)
def build_schedule(bond: Bond, workout_date: date | None = None,
                   workout_price: float | None = None) -> tuple[Period, ...]:
    """Full cash-flow schedule, optionally truncated at a call (workout) date.

    Amounts are per 100 of original face.  At the workout date the remaining
    outstanding is repaid at `workout_price` (per 100), scheduled amortization
    on that date at par.
    """
    cal = get_calendar(bond.calendar)
    raw = _raw_periods(bond)
    ends = {r[1] for r in raw}
    amort = {a.date: a.amount for a in bond.amortization}
    if not set(amort) <= ends:
        bad = sorted(set(amort) - ends)
        raise TermSheetError(f"{bond.bond_id}: amortization dates {bad} are not coupon dates")

    horizon = workout_date or bond.maturity_date
    final_price = bond.redemption_price if workout_date is None else workout_price
    if workout_date is not None and (final_price is None or not bond.issue_date < workout_date <= bond.maturity_date):
        raise TermSheetError(f"{bond.bond_id}: invalid workout {workout_date} @ {workout_price}")

    out: list[Period] = []
    outstanding = 100.0
    for i, (start, end, notional, regular) in enumerate(raw):
        if start >= horizon:
            break
        final = end >= horizon
        if final and end > horizon:          # call inside a period: truncate
            end, regular = horizon, False
        pay = cal.adjust(end, bond.maturity_roll if final else bond.payment_roll)
        accrual_end = end
        if final and bond.redemption_accrual_adjusted and start < pay < end:
            accrual_end = pay                 # interest only up to the rolled redemption date
            regular = False
        coupon = q(_coupon(bond, notional, start, accrual_end, regular, outstanding))
        principal = amort.get(end, 0.0)
        if final:
            principal += (outstanding - principal) * final_price / 100.0
        principal = q(principal)
        out.append(Period(i, start, accrual_end, pay, notional, regular, outstanding, coupon, principal))
        outstanding -= amort.get(end, 0.0)
        if final:
            break
    return tuple(out)


# ---------------------------------------------------------------------- settlement
@dataclass(frozen=True)
class Settlement:
    settlement_date: date
    accrued: float                 # accrued interest per 100 original face (negative when ex)
    flows: tuple[Period, ...]      # periods whose cash flows the buyer receives
    current: Period                # period containing the settlement date
    ex_coupon: bool


def quote_factor(bond: Bond, st: Settlement) -> float:
    """Divisor that converts amounts per 100 *original* face into the bond's
    quote basis: 1 for ORIGINAL, outstanding/100 for OUTSTANDING (the face the
    buyer actually receives flows on, i.e. after any redemption it misses)."""
    if bond.quote_basis.value == "ORIGINAL" or not st.flows:
        return 1.0
    return st.flows[0].outstanding / 100.0


@lru_cache(maxsize=65536)
def _accrual_ends(bond: Bond, workout_date: date | None, workout_price: float | None) -> tuple[date, ...]:
    return tuple(p.accrual_end for p in build_schedule(bond, workout_date, workout_price))


def trade_to_settlement(bond: Bond, trade_date: date) -> date:
    """T + settlement_days business days on the bond's calendar."""
    return get_calendar(bond.calendar).add_business_days(trade_date, bond.settlement_days)


def settle(bond: Bond, settlement_date: date, workout_date: date | None = None,
           workout_price: float | None = None) -> Settlement:
    """Accrued interest and buyer's remaining cash flows at a settlement date."""
    if settlement_date < bond.issue_date:
        raise SettlementError(f"{bond.bond_id}: settlement {settlement_date} before issue {bond.issue_date}")
    periods = build_schedule(bond, workout_date, workout_price)
    idx = bisect_right(_accrual_ends(bond, workout_date, workout_price), settlement_date)
    if idx >= len(periods):
        raise SettlementError(f"{bond.bond_id}: settlement {settlement_date} is on/after redemption")
    cur = periods[idx]

    record_date = cur.accrual_end - timedelta(days=bond.record_days)
    ex = bond.record_days > 0 and settlement_date > record_date
    if ex and idx == len(periods) - 1:
        raise SettlementError(f"{bond.bond_id}: settlement {settlement_date} is after the final "
                              f"record date {record_date}; bond is not tradable")

    rate_out = bond.coupon_rate * cur.outstanding
    if ex:
        accrued = -rate_out * accrual_fraction(bond, cur, settlement_date, cur.accrual_end)
        flows = periods[idx + 1:]
    else:
        accrued = rate_out * accrual_fraction(bond, cur, cur.accrual_start, settlement_date)
        flows = periods[idx:]
    return Settlement(settlement_date, q(accrued), flows, cur, ex)
