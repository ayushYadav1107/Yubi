from datetime import date, timedelta

import pytest

from bondengine.calendar import get_calendar
from bondengine.daycount import FIXED_REGULAR_COUPON
from bondengine.schedule import (
    SettlementError,
    add_months,
    build_schedule,
    is_month_end,
    settle,
    trade_to_settlement,
)
from bondengine.synthetic import random_bonds
from bondengine.termsheet import Bond, TermSheetError


def bond(**kw) -> Bond:
    d = dict(bond_id="B", issue_date="2026-01-15", maturity_date="2031-01-15", coupon_rate=0.07)
    d.update(kw)
    return Bond.from_dict(d)


# ------------------------------------------------------------------ date helpers
def test_add_months_clamps_and_eom():
    assert add_months(date(2026, 1, 31), 1) == date(2026, 2, 28)
    assert add_months(date(2028, 2, 29), 12) == date(2029, 2, 28)
    assert add_months(date(2026, 2, 28), 6, eom=True) == date(2026, 8, 31)
    assert add_months(date(2026, 3, 15), -15) == date(2024, 12, 15)
    assert is_month_end(date(2028, 2, 29)) and not is_month_end(date(2028, 2, 28))


# --------------------------------------------------------------- regular schedule
def test_regular_gsec_schedule():
    s = build_schedule(bond(market="IN_GSEC"))
    assert len(s) == 10
    assert all(p.is_regular for p in s)
    assert all(p.coupon == 3.5 for p in s)                # exactly rate/2 per 100
    assert [p.principal for p in s] == [0.0] * 9 + [100.0]
    assert s[0].accrual_start == date(2026, 1, 15) and s[-1].accrual_end == date(2031, 1, 15)


# -------------------------------------------------------------------------- stubs
def test_short_first_stub_icma():
    s = build_schedule(bond(market="US_TSY", issue_date="2026-03-10", maturity_date="2031-06-15", coupon_rate=0.06))
    assert len(s) == 11
    first = s[0]
    assert (first.accrual_start, first.accrual_end) == (date(2026, 3, 10), date(2026, 6, 15))
    assert not first.is_regular
    assert first.notional == ((date(2025, 12, 15), date(2026, 6, 15)),)
    # 97 stub days in a 182-day reference period
    assert first.coupon == pytest.approx(6.0 * 97 / 364, abs=1e-10)
    assert all(p.coupon == 3.0 for p in s[1:])


def test_long_first_stub_icma():
    s = build_schedule(bond(market="US_TSY", issue_date="2026-03-10", maturity_date="2031-06-15",
                            coupon_rate=0.06, stub="LONG_FIRST"))
    assert len(s) == 10
    first = s[0]
    assert first.accrual_end == date(2026, 12, 15)
    assert len(first.notional) == 2
    assert first.coupon == pytest.approx(6.0 * 97 / 364 + 3.0, abs=1e-10)


def test_explicit_first_coupon_date_forward_eom():
    s = build_schedule(bond(market="US_TSY", issue_date="2026-03-10", first_coupon_date="2026-09-30",
                            maturity_date="2031-03-31"))
    assert len(s) == 10
    assert s[0].accrual_end == date(2026, 9, 30)
    assert all(is_month_end(p.accrual_end) for p in s)
    assert all(p.is_regular for p in s[1:])


def test_first_coupon_date_must_be_on_grid_when_penultimate_given():
    b = bond(market="US_TSY", issue_date="2026-03-10", first_coupon_date="2026-09-20",
             penultimate_coupon_date="2030-09-30", maturity_date="2031-03-31")
    with pytest.raises(TermSheetError, match="grid"):
        build_schedule(b)


def test_penultimate_gives_short_last_stub():
    b = bond(issue_date="2026-01-15", penultimate_coupon_date="2030-07-15", maturity_date="2030-09-01")
    s = build_schedule(b)
    last = s[-1]
    assert (last.accrual_start, last.accrual_end) == (date(2030, 7, 15), date(2030, 9, 1))
    assert not last.is_regular
    assert all(p.is_regular for p in s[:-1])


def test_short_and_long_last_stub_30_360():
    s = build_schedule(bond(issue_date="2026-01-15", maturity_date="2028-03-01", coupon_rate=0.09, stub="SHORT_LAST"))
    assert len(s) == 5
    assert s[-1].accrual_start == date(2028, 1, 15)
    assert s[-1].coupon == pytest.approx(9.0 * 46 / 360, abs=1e-10)     # 30/360: Jan15 -> Mar1 = 46 days

    s = build_schedule(bond(issue_date="2026-01-15", maturity_date="2028-03-01", coupon_rate=0.09, stub="LONG_LAST"))
    assert len(s) == 4
    assert s[-1].accrual_start == date(2027, 7, 15)
    assert len(s[-1].notional) == 2
    assert s[-1].coupon == pytest.approx(9.0 * 226 / 360, abs=1e-10)


def test_end_of_month_rule():
    on = build_schedule(bond(market="US_TSY", issue_date="2026-02-28", maturity_date="2031-02-28"))
    off = build_schedule(bond(market="US_TSY", issue_date="2026-02-28", maturity_date="2031-02-28", end_of_month=False))
    assert date(2028, 2, 29) in {p.accrual_end for p in on}
    assert all(is_month_end(p.accrual_end) for p in on)
    assert {p.accrual_end.day for p in off if p.accrual_end.month == 8} == {28}


def test_no_day_drift_from_month_end_anchor():
    s = build_schedule(bond(issue_date="2026-08-31", maturity_date="2030-08-31", end_of_month=False))
    aug = [p.accrual_end for p in s if p.accrual_end.month == 8]
    assert all(d.day == 31 for d in aug)          # never drifts to 28 after a February


def test_zero_coupon_single_period():
    s = build_schedule(bond(coupon_rate=0.0, frequency=0))
    assert len(s) == 1 and s[0].coupon == 0.0 and s[0].principal == 100.0


# ------------------------------------------------------- SEBI / holiday conventions
def test_sebi_coupon_on_holiday_paid_next_day_amount_unchanged():
    s = build_schedule(bond(market="IN_CORP", issue_date="2025-10-02", maturity_date="2030-10-02", coupon_rate=0.08))
    p0 = s[0]
    assert p0.accrual_end == date(2026, 10, 2)          # accrual unadjusted
    assert p0.payment_date == date(2026, 10, 5)         # Gandhi Jayanti (Fri) -> Monday
    assert p0.coupon == pytest.approx(8.0, abs=1e-10)   # 365/365


def test_sebi_leap_year_period_uses_366():
    s = build_schedule(bond(market="IN_CORP", issue_date="2025-10-02", maturity_date="2030-10-02", coupon_rate=0.08))
    leap = next(p for p in s if p.accrual_start == date(2027, 10, 2))
    assert (leap.accrual_end - leap.accrual_start).days == 366
    assert leap.coupon == pytest.approx(8.0, abs=1e-10)  # 366/366, not 366/365


def test_sebi_redemption_on_holiday_previous_day_with_short_interest():
    s = build_schedule(bond(market="IN_CORP", issue_date="2025-10-02", maturity_date="2030-10-02", coupon_rate=0.08))
    last = s[-1]
    assert last.payment_date == date(2030, 10, 1)
    assert last.accrual_end == date(2030, 10, 1)
    assert last.coupon == pytest.approx(8.0 * 364 / 365, abs=1e-10)
    assert last.principal == 100.0


# ------------------------------------------------------------ amortization & calls
def amort_bond(**kw):
    return bond(issue_date="2026-06-15", maturity_date="2030-06-15", frequency=1, coupon_rate=0.10, **kw)


def test_amortizing_coupons_follow_outstanding():
    s = build_schedule(amort_bond(amortization=[{"date": "2028-06-15", "amount": 25},
                                                {"date": "2029-06-15", "amount": 25}]))
    assert [p.coupon for p in s] == pytest.approx([10, 10, 7.5, 5])
    assert [p.principal for p in s] == pytest.approx([0, 25, 25, 50])
    assert [p.outstanding for p in s] == pytest.approx([100, 100, 75, 50])


def test_amortization_must_be_on_coupon_date():
    with pytest.raises(TermSheetError, match="not coupon dates"):
        build_schedule(amort_bond(amortization=[{"date": "2028-01-01", "amount": 25}]))


def test_call_on_coupon_date_truncates_schedule():
    s = build_schedule(amort_bond(), date(2028, 6, 15), 101.0)
    assert len(s) == 2
    assert s[-1].principal == pytest.approx(101.0)


def test_call_inside_period_pays_partial_coupon():
    s = build_schedule(amort_bond(), date(2028, 12, 15), 100.5)
    assert len(s) == 3
    assert s[-1].accrual_end == date(2028, 12, 15)
    assert s[-1].coupon == pytest.approx(5.0)        # 30/360 half year
    assert s[-1].principal == pytest.approx(100.5)


def test_call_with_amortization_same_day():
    s = build_schedule(amort_bond(amortization=[{"date": "2028-06-15", "amount": 20}]), date(2028, 6, 15), 102.0)
    assert s[-1].principal == pytest.approx(20 + 80 * 1.02)


# ------------------------------------------------------------------ accrued interest
def test_accrued_icma():
    st = settle(bond(market="US_TSY", issue_date="2026-01-15", maturity_date="2036-01-15", coupon_rate=0.05),
                date(2026, 3, 1))
    assert st.accrued == pytest.approx(5.0 * 45 / (2 * 181), abs=1e-10)
    assert not st.ex_coupon and len(st.flows) == 20


def test_accrued_gsec_30_360():
    st = settle(bond(market="IN_GSEC", issue_date="2025-08-14", maturity_date="2033-08-14", coupon_rate=0.0718),
                date(2026, 3, 3))
    assert st.accrued == pytest.approx(7.18 * 19 / 360, abs=1e-10)


def test_settlement_on_coupon_date_has_zero_accrued():
    b = bond(market="IN_GSEC")
    st = settle(b, date(2027, 1, 15))
    assert st.accrued == 0.0
    assert st.flows[0].accrual_start == date(2027, 1, 15)
    assert settle(b, b.issue_date).accrued == 0.0


def test_settlement_outside_life_rejected():
    b = bond(market="IN_GSEC")
    with pytest.raises(SettlementError):
        settle(b, date(2025, 12, 31))
    with pytest.raises(SettlementError):
        settle(b, date(2031, 1, 15))


def test_ex_coupon_record_date():
    b = bond(market="IN_CORP", issue_date="2025-10-02", maturity_date="2030-10-02", coupon_rate=0.08)
    cum = settle(b, date(2026, 9, 17))                   # on the record date -> cum
    assert not cum.ex_coupon
    assert cum.accrued == pytest.approx(8.0 * 350 / 365, abs=1e-10)
    ex = settle(b, date(2026, 9, 18))                    # after record date -> ex
    assert ex.ex_coupon
    assert ex.accrued == pytest.approx(-8.0 * 14 / 365, abs=1e-10)
    assert ex.flows[0].accrual_end == date(2027, 10, 2)  # buyer misses the 2026 coupon
    with pytest.raises(SettlementError, match="not tradable"):
        settle(b, date(2030, 9, 25))


def test_trade_to_settlement_t_plus_1():
    assert trade_to_settlement(bond(market="IN_GSEC"), date(2026, 1, 23)) == date(2026, 1, 27)


# ------------------------------------------------------------ randomized invariants
RANDOM_BONDS = random_bonds(400, seed=42)


@pytest.mark.parametrize("b", RANDOM_BONDS, ids=lambda b: b.bond_id)
def test_schedule_invariants(b: Bond):
    s = build_schedule(b)
    cal = get_calendar(b.calendar)

    # 1. contiguous accrual periods covering [issue, maturity]
    assert s[0].accrual_start == b.issue_date
    for p, q in zip(s, s[1:]):
        assert p.accrual_end == q.accrual_start
        assert p.accrual_start < p.accrual_end
    assert s[-1].accrual_end <= b.maturity_date

    # 2. payment dates are business days near their accrual end
    for p in s:
        assert cal.is_business_day(p.payment_date)
        assert abs((p.payment_date - p.accrual_end).days) <= 7 or p is s[-1]

    # 3. notional windows are contiguous and cover the period
    for p in s:
        assert p.notional[0][0] <= p.accrual_start and p.notional[-1][1] >= p.accrual_end
        for (a0, a1), (b0, b1) in zip(p.notional, p.notional[1:]):
            assert a1 == b0
        if p.is_regular:
            assert p.notional == ((p.accrual_start, p.accrual_end),)

    # 4. principal conservation: amortization at par + remainder at redemption price
    amort = sum(a.amount for a in b.amortization)
    expected = amort + (100.0 - amort) * b.redemption_price / 100.0
    assert sum(p.principal for p in s) == pytest.approx(expected, abs=1e-8)
    assert all(p.coupon >= 0 for p in s)
    # outstanding never increases and is never negative
    assert all(p.outstanding >= q.outstanding > 0 for p, q in zip(s, s[1:]))

    # 5. period count is consistent with tenor (at most one stub merge either way)
    if b.frequency:
        months = (b.maturity_date.year - b.issue_date.year) * 12 + b.maturity_date.month - b.issue_date.month
        assert abs(len(s) - months / b.months_per_period) <= 2
    else:
        assert len(s) == 1


def test_random_bonds_cover_convention_space():
    """Guard against a degenerate generator (e.g. re-seeding per bond)."""
    assert len({b.issue_date for b in RANDOM_BONDS}) > 300
    assert {b.market for b in RANDOM_BONDS} == {"GENERIC", "IN_GSEC", "IN_CORP", "US_TSY", "EUROBOND"}
    assert {b.frequency for b in RANDOM_BONDS} == {0, 1, 2, 4, 12}
    assert any(b.amortization for b in RANDOM_BONDS) and any(b.calls for b in RANDOM_BONDS)


@pytest.mark.parametrize("b", RANDOM_BONDS[:150], ids=lambda b: b.bond_id)
def test_accrued_invariants(b: Bond):
    """Accrued is zero at period start, monotone within a cum period, and for
    actual-day conventions reaches exactly the coupon at period end."""
    sched = build_schedule(b)
    for p in sched[:3]:
        prev = -1.0
        d = p.accrual_start
        step = max(1, (p.accrual_end - p.accrual_start).days // 10)
        while d < p.accrual_end:
            try:
                st = settle(b, d)
            except SettlementError:
                # only legal rejection: inside the final period's record-date window
                assert p is sched[-1] and b.record_days > 0
                assert d > p.accrual_end - timedelta(days=b.record_days)
                break
            if st.ex_coupon:
                assert st.accrued <= 0
                break
            if d == p.accrual_start:
                assert st.accrued == 0.0
            assert st.accrued >= prev - 1e-12
            prev = st.accrued
            d += timedelta(days=step)
        if b.day_count not in FIXED_REGULAR_COUPON and p is not build_schedule(b)[-1]:
            last_day = p.accrual_end - timedelta(days=1)
            st = settle(b, last_day)
            if not st.ex_coupon:
                daily = p.coupon / (p.accrual_end - p.accrual_start).days
                assert st.accrued == pytest.approx(p.coupon - daily, abs=1e-9)
