"""Day-count conventions.

Every function returns the accrual year fraction between two dates.
ACT/ACT ICMA additionally needs the regular reference period that contains
the accrual interval and the coupon frequency.
"""
from __future__ import annotations

from datetime import date
from enum import Enum


class DayCount(str, Enum):
    ACT_360 = "ACT/360"
    ACT_365F = "ACT/365F"
    ACT_ACT_ISDA = "ACT/ACT ISDA"
    ACT_ACT_ICMA = "ACT/ACT ICMA"
    # SEBI (Indian corporate bonds): actual days / 365, or / 366 when the
    # coupon period contains 29 February. Needs the coupon period as reference.
    ACT_ACT_SEBI = "ACT/ACT SEBI"
    THIRTY_360 = "30/360"      # US bond basis; also used for Indian G-Secs
    THIRTY_E_360 = "30E/360"   # Eurobond basis


# Conventions under which a *regular* coupon is exactly rate / frequency,
# independent of the number of actual days in the period.
FIXED_REGULAR_COUPON = frozenset({DayCount.ACT_ACT_ICMA, DayCount.THIRTY_360, DayCount.THIRTY_E_360})

# Conventions that need the enclosing coupon (reference) period.
NEEDS_REFERENCE = frozenset({DayCount.ACT_ACT_ICMA, DayCount.ACT_ACT_SEBI})


def contains_feb29(start: date, end: date) -> bool:
    """True if 29 Feb falls in the half-open interval (start, end]."""
    for y in range(start.year, end.year + 1):
        if _is_leap(y) and start < date(y, 2, 29) <= end:
            return True
    return False


def _is_leap(y: int) -> bool:
    return y % 4 == 0 and (y % 100 != 0 or y % 400 == 0)


def _thirty_360(d1: date, d2: date, european: bool) -> int:
    dd1, dd2 = d1.day, d2.day
    if dd1 == 31:
        dd1 = 30
    if dd2 == 31 and (european or dd1 == 30):
        dd2 = 30
    return 360 * (d2.year - d1.year) + 30 * (d2.month - d1.month) + (dd2 - dd1)


def _act_act_isda(d1: date, d2: date) -> float:
    if d1.year == d2.year:
        return (d2 - d1).days / (366 if _is_leap(d1.year) else 365)
    frac = (date(d1.year + 1, 1, 1) - d1).days / (366 if _is_leap(d1.year) else 365)
    frac += d2.year - d1.year - 1
    frac += (d2 - date(d2.year, 1, 1)).days / (366 if _is_leap(d2.year) else 365)
    return frac


def day_count(conv: DayCount, d1: date, d2: date) -> int:
    """Number of days between d1 and d2 under the convention's day-counting rule."""
    if conv == DayCount.THIRTY_360:
        return _thirty_360(d1, d2, european=False)
    if conv == DayCount.THIRTY_E_360:
        return _thirty_360(d1, d2, european=True)
    return (d2 - d1).days


def year_fraction(
    conv: DayCount,
    d1: date,
    d2: date,
    ref_start: date | None = None,
    ref_end: date | None = None,
    freq: int | None = None,
) -> float:
    """Accrual fraction of a year from d1 to d2 (d1 <= d2)."""
    if d2 < d1:
        raise ValueError(f"end {d2} before start {d1}")
    if not isinstance(conv, DayCount):
        conv = DayCount(conv)
    if conv == DayCount.ACT_360:
        return (d2 - d1).days / 360.0
    if conv == DayCount.ACT_365F:
        return (d2 - d1).days / 365.0
    if conv == DayCount.ACT_ACT_ISDA:
        return _act_act_isda(d1, d2)
    if conv in (DayCount.THIRTY_360, DayCount.THIRTY_E_360):
        return day_count(conv, d1, d2) / 360.0
    if ref_start is None or ref_end is None:
        raise ValueError(f"{conv.value} needs ref_start and ref_end")
    if conv == DayCount.ACT_ACT_SEBI:
        return (d2 - d1).days / (366 if contains_feb29(ref_start, ref_end) else 365)
    # ACT/ACT ICMA: days / (freq * days in reference period)
    if not freq:
        raise ValueError("ACT/ACT ICMA needs freq")
    return (d2 - d1).days / (freq * (ref_end - ref_start).days)
