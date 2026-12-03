from datetime import date

import pytest

from bondengine.daycount import DayCount, year_fraction


def test_act_360_and_365f():
    d1, d2 = date(2026, 1, 1), date(2026, 7, 1)  # 181 days
    assert year_fraction(DayCount.ACT_360, d1, d2) == 181 / 360
    assert year_fraction(DayCount.ACT_365F, d1, d2) == 181 / 365


@pytest.mark.parametrize(
    "d1,d2,us,eu",
    [
        (date(2026, 1, 31), date(2026, 2, 28), 28, 28),
        (date(2026, 1, 30), date(2026, 3, 31), 60, 60),   # D1=30 -> D2 31 capped (US)
        (date(2026, 1, 15), date(2026, 3, 31), 76, 75),   # D1<30 -> US keeps 31
        (date(2026, 3, 31), date(2026, 9, 30), 180, 180),
    ],
)
def test_thirty_360_variants(d1, d2, us, eu):
    assert year_fraction(DayCount.THIRTY_360, d1, d2) == us / 360
    assert year_fraction(DayCount.THIRTY_E_360, d1, d2) == eu / 360


def test_act_act_isda_spans_leap_year():
    # 2027-07-01 -> 2028-07-01: 184 days in 2027 (365) + 182 days in 2028 (366)
    yf = year_fraction(DayCount.ACT_ACT_ISDA, date(2027, 7, 1), date(2028, 7, 1))
    assert yf == pytest.approx(184 / 365 + 182 / 366, abs=1e-15)


def test_act_act_icma_full_period_is_one_over_freq():
    s, e = date(2026, 1, 15), date(2026, 7, 15)
    assert year_fraction(DayCount.ACT_ACT_ICMA, s, e, s, e, 2) == 0.5


def test_act_act_icma_partial_period():
    s, e = date(2026, 1, 15), date(2026, 7, 15)  # 181-day period
    yf = year_fraction(DayCount.ACT_ACT_ICMA, s, date(2026, 3, 1), s, e, 2)
    assert yf == pytest.approx(45 / (2 * 181), abs=1e-15)


def test_icma_requires_reference_period():
    with pytest.raises(ValueError):
        year_fraction(DayCount.ACT_ACT_ICMA, date(2026, 1, 1), date(2026, 2, 1))


def test_reversed_dates_rejected():
    with pytest.raises(ValueError):
        year_fraction(DayCount.ACT_360, date(2026, 2, 1), date(2026, 1, 1))


@pytest.mark.parametrize("conv", [c for c in DayCount if c != DayCount.ACT_ACT_ICMA])
def test_additivity_invariant(conv):
    # Splitting an interval at a mid point must not change the total accrual
    # (holds exactly for ACT-based conventions; 30/360 holds away from month-end clamps).
    a, m, b = date(2026, 2, 10), date(2026, 5, 20), date(2027, 3, 3)
    whole = year_fraction(conv, a, b)
    parts = year_fraction(conv, a, m) + year_fraction(conv, m, b)
    assert whole == pytest.approx(parts, abs=1e-14)
