"""Tests for the 50-digit reference pricer.

Expected values come from closed-form identities, not from the code under test:
* a bond priced at its own coupon on a coupon date is worth exactly par;
* between coupons, dirty = (par + c/f) * (1 + y/f)^-w at y = c;
* zero coupon: P = R * (1 + y/m)^-(m*T), Macaulay duration = T.
"""
import random
from datetime import date
from decimal import Decimal, getcontext, localcontext
from fractions import Fraction

import pytest

from bondengine import reference as ref
from bondengine.io import load_bonds
from bondengine.schedule import PricingError, SettlementError
from bondengine.synthetic import random_bonds, random_settlement
from bondengine.termsheet import Bond

getcontext().prec = 50   # expected values below must be computed at oracle precision
EXACT = Decimal("1e-40")


def D(x) -> Decimal:
    return Decimal(str(x))


def dpow(base: Decimal, num: int, den: int) -> Decimal:
    with localcontext() as c:
        c.prec = 50
        return base ** (Decimal(num) / Decimal(den))


def gsec() -> Bond:
    return Bond.from_dict(dict(bond_id="GS", market="IN_GSEC", issue_date="2023-08-14",
                               maturity_date="2033-08-14", coupon_rate=0.0718))


# ------------------------------------------------------------- closed-form identities
def test_par_bond_on_coupon_date_is_exactly_par():
    p = ref.price(gsec(), date(2026, 8, 14), "0.0718")
    assert p.accrued == 0
    assert abs(p.clean - 100) < EXACT


def test_street_identity_between_coupons_30_360():
    # 30/360: Mar 3 -> Aug 14 = 161 days of a 180-day period; accrued 19/360 * 7.18
    p = ref.price(gsec(), date(2026, 3, 3), "0.0718")
    expected = D("103.59") * dpow(D("1.0359"), -161, 180)
    assert abs(p.dirty - expected) < EXACT
    assert p.accrued == D("0.3789444444")          # quantized to 1e-10
    assert p.clean == p.dirty - p.accrued


def test_street_identity_between_coupons_icma():
    b = Bond.from_dict(dict(bond_id="UST", market="US_TSY", issue_date="2026-01-15",
                            maturity_date="2036-01-15", coupon_rate=0.05))
    p = ref.price(b, date(2026, 3, 1), "0.05")
    expected = D("102.5") * dpow(D("1.025"), -136, 181)   # 136 of 181 actual days remain
    assert abs(p.dirty - expected) < EXACT


def test_sebi_xirr_hand_example():
    b = Bond.from_dict(dict(bond_id="NCD", market="IN_CORP", issue_date="2026-06-01",
                            maturity_date="2027-06-01", coupon_rate=0.08))
    assert abs(ref.price(b, date(2026, 6, 1), "0.08").dirty - 100) < EXACT   # 108 / 1.08
    p = ref.price(b, date(2026, 12, 1), "0.08")
    assert abs(p.dirty - D(108) * dpow(D("1.08"), -182, 365)) < EXACT       # 182 days to pay
    assert p.accrued == D("4.0109589041")                                    # 8 * 183/365


def test_sebi_xirr_discounts_to_rolled_payment_date():
    b = Bond.from_dict(dict(bond_id="NCD", market="IN_CORP", issue_date="2025-10-02",
                            maturity_date="2030-10-02", coupon_rate=0.08))
    cf = ref.cash_flows(b, date(2026, 1, 15))
    # coupon 2026-10-02 (holiday) is paid 2026-10-05; redemption rolled back to 2030-10-01
    assert cf.times[0] == Fraction((date(2026, 10, 5) - date(2026, 1, 15)).days, 365)
    assert cf.times[-1] == Fraction((date(2030, 10, 1) - date(2026, 1, 15)).days, 365)


def test_zero_coupon_closed_form_and_duration():
    b = Bond.from_dict(dict(bond_id="Z", issue_date="2026-01-01", maturity_date="2031-01-01",
                            coupon_rate=0.0, frequency=0, compounding=2, day_count="ACT/365F"))
    p = ref.price(b, date(2026, 1, 1), "0.07")
    assert abs(p.dirty - 100 * dpow(D("1.035"), -2 * 1826, 365)) < EXACT
    assert abs(p.macaulay - D(1826) / D(365)) < EXACT
    assert abs(p.modified - p.macaulay / D("1.035")) < EXACT


# ------------------------------------------------------------ risk vs finite difference
@pytest.mark.parametrize("bond_id", ["GS-718-2033", "NBFC-925-2029", "INFRA-860-2030-AMORT", "MFI-1050-2029-QTR"])
def test_duration_and_convexity_match_finite_differences(bond_id):
    b = next(x for x in load_bonds("data/termsheets/sample_bonds.json") if x.bond_id == bond_id)
    s, y, h = date(2026, 7, 7), D("0.081"), D("1e-12")
    p0 = ref.price(b, s, y)
    up, dn = ref.price(b, s, y + h).dirty, ref.price(b, s, y - h).dirty
    fd_mod = (dn - up) / (2 * h) / p0.dirty
    fd_cvx = (up + dn - 2 * p0.dirty) / (h * h) / p0.dirty
    assert abs(fd_mod - p0.modified) < D("1e-18")
    assert abs(fd_cvx - p0.convexity) < D("1e-8")
    assert abs(p0.dv01 - p0.modified * p0.dirty / 10000) < EXACT


# ------------------------------------------------------------------ round trip & shape
RNG = random.Random(7)
CASES = []
for _b in random_bonds(120, seed=11):
    for _ in range(3):
        try:
            _s = random_settlement(RNG, _b)
            ref.cash_flows(_b, _s)
        except SettlementError:
            continue
        CASES.append((_b, _s, D(round(RNG.uniform(-0.005, 0.25), 6))))


@pytest.mark.parametrize("b,s,y", CASES, ids=lambda v: getattr(v, "bond_id", str(v)))
def test_yield_price_round_trip(b, s, y):
    p = ref.price(b, s, y)
    y2 = ref.yield_from_price(b, s, p.clean)
    assert abs(y2 - y) < D("1e-28")


@pytest.mark.parametrize("b,s,y", CASES[:80], ids=lambda v: getattr(v, "bond_id", str(v)))
def test_price_is_decreasing_and_convex_in_yield(b, s, y):
    h = D("0.0025")
    lo, mid, hi = (ref.price(b, s, y + k * h).dirty for k in (-1, 0, 1))
    assert lo > mid > hi
    assert lo + hi - 2 * mid > 0
    assert ref.price(b, s, y).modified > 0


def test_negative_yield_round_trip_prices_above_cash():
    b, s = gsec(), date(2026, 8, 14)
    p = ref.price(b, s, "-0.004")
    assert p.dirty > sum(ref.cash_flows(b, s).amounts)
    assert abs(ref.yield_from_price(b, s, p.clean) - D("-0.004")) < D("1e-28")


# ----------------------------------------------------------------------- ex-coupon
def test_ex_coupon_price_drops_by_the_coupon():
    b = Bond.from_dict(dict(bond_id="NCD", market="IN_CORP", issue_date="2025-10-02",
                            maturity_date="2030-10-02", coupon_rate=0.08))
    cum = ref.price(b, date(2026, 9, 17), "0.08")
    ex = ref.price(b, date(2026, 9, 18), "0.08")
    assert ex.accrued < 0 < cum.accrued
    assert cum.dirty - ex.dirty == pytest.approx(D(8), abs=D("0.1"))   # ~ PV of the missed coupon
    assert abs(ex.clean - cum.clean) < D("0.05")                       # clean price is continuous


# ---------------------------------------------------------------------- yield to worst
def callable_bond() -> Bond:
    return next(x for x in load_bonds("data/termsheets/sample_bonds.json") if x.bond_id == "BANK-975-2034-CALL")


def test_premium_callable_is_worked_to_first_call():
    b, s = callable_bond(), date(2026, 6, 1)
    w = ref.yield_to_worst(b, s, "104")
    assert (w.kind, w.date) == ("CALL", date(2029, 6, 28))
    assert w.yield_ < ref.yield_from_price(b, s, "104")


def test_discount_callable_is_worked_to_maturity():
    w = ref.yield_to_worst(callable_bond(), date(2026, 6, 1), "96")
    assert (w.kind, w.date) == ("MATURITY", date(2034, 6, 28))


def test_workouts_skip_past_calls():
    ws = ref.workouts(callable_bond(), date(2030, 1, 1), "100")
    assert [w.date for w in ws] == [date(2031, 6, 28), date(2034, 6, 28)]


# -------------------------------------------------------------------------- errors
def test_rejects_non_positive_dirty_price():
    with pytest.raises(PricingError, match="positive"):
        ref.yield_from_price(gsec(), date(2026, 3, 3), "-1")


def test_rejects_yield_at_or_below_minus_m():
    with pytest.raises(PricingError, match="compounding base"):
        ref.price(gsec(), date(2026, 3, 3), "-2")


def test_rejects_unreachable_price():
    # Even 1e12 is reachable (y ~ -157%); only prices beyond PV at the
    # y -> -m bound are impossible.
    y = ref.yield_from_price(gsec(), date(2026, 3, 3), "1e12")
    assert y < -1
    assert abs(ref.price(gsec(), date(2026, 3, 3), y).clean - D("1e12")) < D("1e-15")
    with pytest.raises(PricingError, match="below"):
        ref.yield_from_price(gsec(), date(2026, 3, 3), "1e200")
