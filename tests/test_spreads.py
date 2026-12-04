import math
import random
from datetime import date

import numpy as np
import pytest

from bondengine import engine as eng
from bondengine import reference as ref
from bondengine import spreads as sp
from bondengine.curve import ZeroCurve, load_curve
from bondengine.io import load_bonds
from bondengine.schedule import SettlementError
from bondengine.synthetic import random_bonds, random_settlement
from bondengine.termsheet import Bond

CURVE = load_curve("data/curves/IN_GSEC_PAR.json")
SAMPLES = load_bonds("data/termsheets/sample_bonds.json")
S = date(2026, 7, 7)


def sample_book():
    sets = [max(S, b.issue_date) for b in SAMPLES]
    return eng.build_book(SAMPLES, sets)


def random_book(n=150, seed=21):
    rng = random.Random(seed)
    bonds, sets = [], []
    for b in random_bonds(n, seed=seed):
        s = random_settlement(rng, b)
        try:
            eng.instrument_flows(b, s)
        except SettlementError:
            continue
        bonds.append(b); sets.append(s)
    return eng.build_book(bonds, sets)


# --------------------------------------------------------------- closed forms
def test_xirr_bond_on_flat_curve_has_exact_z_spread():
    """XIRR time == curve time (ACT/365 to payment) so exp(-(z0+s)) = 1/(1+y)."""
    b = Bond.from_dict(dict(bond_id="NCD", market="IN_CORP", issue_date="2025-10-02",
                            maturity_date="2030-10-02", coupon_rate=0.08))
    flat = ZeroCurve(np.array([1.0]), np.array([0.06]))
    book = eng.build_book([b], [date(2026, 1, 15)])
    for y in (0.0, 0.05, 0.0915, 0.2):
        clean = eng.price_from_yield(book, y).clean
        s = sp.z_spread(book, flat, clean).z_spread[0]
        assert s == pytest.approx(math.log1p(y) - 0.06, abs=1e-12)


def test_effective_duration_equals_macaulay_for_xirr_bond_on_flat_curve():
    b = Bond.from_dict(dict(bond_id="NCD", market="IN_CORP", issue_date="2025-10-02",
                            maturity_date="2032-10-02", coupon_rate=0.09))
    flat = ZeroCurve(np.array([1.0]), np.array([0.065]))
    book = eng.build_book([b], [date(2026, 1, 15)])
    y = math.expm1(0.065 + 0.012)
    clean = eng.price_from_yield(book, y).clean
    z = sp.z_spread(book, flat, clean).z_spread
    risk = sp.curve_risk(book, flat, z)
    # continuous parallel shift <-> Macaulay duration in ACT/365 years
    assert risk.effective_duration[0] == pytest.approx(eng.price_from_yield(book, y).macaulay[0], rel=1e-8)


# --------------------------------------------------------------- z-spread
def test_z_spread_round_trip_random_book():
    book = random_book()
    rng = np.random.default_rng(3)
    s_true = rng.uniform(-0.01, 0.06, book.n)
    clean = sp.price_from_z_spread(book, CURVE, s_true)["clean"]
    res = sp.z_spread(book, CURVE, clean)
    ok = book.valid
    np.testing.assert_allclose(res.z_spread[ok], s_true[ok], atol=1e-11)
    assert res.iterations < sp.MAX_ITER


def test_bond_priced_on_curve_has_zero_spread_and_spread_is_monotone():
    book = sample_book()
    p0 = sp.price_from_z_spread(book, CURVE, 0.0)["clean"]
    np.testing.assert_allclose(sp.z_spread(book, CURVE, p0).z_spread, 0.0, atol=1e-12)
    rich = sp.z_spread(book, CURVE, p0 + 1.0).z_spread
    assert np.all(rich < 0)


def test_z_spread_bad_rows_isolated():
    book = sample_book()
    clean = np.full(book.n, 100.0)
    clean[1] = -50.0
    res = sp.z_spread(book, CURVE, clean)
    assert np.isnan(res.z_spread[1]) and "positive" in res.errors[1]
    assert np.isfinite(np.delete(res.z_spread, 1)).all()


def test_z_spread_batch_vs_single_bit_identical():
    book = sample_book()
    clean = np.full(book.n, 99.5)
    full = sp.z_spread(book, CURVE, clean).z_spread
    for i, b in enumerate(SAMPLES):
        one = eng.build_book([b], [max(S, b.issue_date)])
        assert sp.z_spread(one, CURVE, clean[:1]).z_spread[0] == full[i]


# --------------------------------------------------------------- g-spread
def test_g_spread_against_benchmark_par_yield():
    book = sample_book()
    y = eng.yield_from_price(book, 100.0).yield_
    g = sp.g_spread(book, CURVE, y)
    gs = 0  # GS-718-2033: benchmark par yield at its final *payment* date, semi-annual
    # 2033-08-14 is a Sunday; Aug 15 is Independence Day -> paid Tue 2033-08-16
    t_mat = (date(2033, 8, 16) - S).days / 365
    assert g[gs] == pytest.approx(y[gs] - CURVE.par_yield(t_mat, 2), abs=1e-12)
    assert np.isfinite(g).all()


# ------------------------------------------------------------------- risk
def test_key_rate_durations_sum_to_effective_duration():
    book = random_book(200, seed=8)
    z = np.full(book.n, 0.01)
    r = sp.curve_risk(book, CURVE, z)
    ok = book.valid
    np.testing.assert_allclose(r.key_rate_durations[ok].sum(axis=1), r.effective_duration[ok], rtol=1e-13)
    assert np.all(r.effective_duration[ok] >= 0)
    assert np.all(r.effective_convexity[ok] >= 0)


def test_analytic_curve_risk_matches_bump_and_reprice():
    book = random_book(120, seed=4)
    z = np.full(book.n, 0.012)
    r = sp.curve_risk(book, CURVE, z)
    h = 1e-5
    up = sp.price_from_z_spread(book, CURVE.shifted(h * 1e4), z)["dirty"]
    dn = sp.price_from_z_spread(book, CURVE.shifted(-h * 1e4), z)["dirty"]
    ok = book.valid
    fd_dur = (dn - up) / (2 * h * r.dirty)
    fd_cvx = (dn + up - 2 * r.dirty) / (h * h * r.dirty)
    np.testing.assert_allclose(r.effective_duration[ok], fd_dur[ok], rtol=1e-7)
    np.testing.assert_allclose(r.effective_convexity[ok], fd_cvx[ok], rtol=1e-3)


def test_key_rate_concentrates_at_maturity_for_zero_coupon():
    z = Bond.from_dict(dict(bond_id="Z", issue_date="2026-07-07", maturity_date="2033-07-06",
                            coupon_rate=0.0, frequency=0, day_count="ACT/365F"))
    book = eng.build_book([z], [S])
    r = sp.curve_risk(book, CURVE, 0.0)
    krd = dict(zip(r.keys, r.key_rate_durations[0]))
    assert krd[7.0] == pytest.approx(r.effective_duration[0], rel=1e-3)   # ~7y point
    assert abs(krd[2.0]) < 1e-12


def test_parallel_scenario_matches_full_reprice_on_shifted_curve():
    book = sample_book()
    z = np.full(book.n, 0.015)
    pnl = sp.scenario_pnl(book, CURVE, z)
    p0 = sp.price_from_z_spread(book, CURVE, z)["dirty"]
    p_up = sp.price_from_z_spread(book, CURVE.shifted(100), z)["dirty"]
    np.testing.assert_allclose(pnl["parallel +100bp"], p_up - p0, atol=1e-9)
    # rates up -> prices down; rates down -> prices up; convexity: |down| > |up|
    assert np.all(pnl["parallel +100bp"] < 0) and np.all(pnl["parallel -100bp"] > 0)
    assert np.all(pnl["parallel -100bp"] > -pnl["parallel +100bp"])
    assert set(sp.STANDARD_SCENARIOS) <= set(pnl)


def test_scenario_shapes():
    t = np.array([0.0, 5.0, 10.0, 30.0])
    sc = sp.STANDARD_SCENARIOS
    np.testing.assert_allclose(sc["bear steepener (0y +0 / 10y +50)"](t), [0, 25, 50, 50])
    np.testing.assert_allclose(sc["bull flattener (0y -0 / 10y -50)"](t), [0, -25, -50, -50])
    np.testing.assert_allclose(sc["twist (0y +50 / 10y -50)"](t), [50, 0, -50, -50])


def test_price_yield_profile_matches_engine():
    book = sample_book()
    ys = np.linspace(0.0, 0.2, 21)
    prof = sp.price_yield_profile(book, 0, ys)
    for y, p in zip(ys, prof):
        one = eng.price_from_yield(book, np.where(np.arange(book.n) == 0, y, 0.07))
        assert p == pytest.approx(one.clean[0], abs=1e-10)
    assert np.all(np.diff(prof) < 0)


# ------------------------------------------------------------- quote basis
def amortizing(basis):
    return Bond.from_dict(dict(bond_id="AM", market="IN_CORP", issue_date="2025-01-10",
                               maturity_date="2030-01-10", coupon_rate=0.086, quote_basis=basis,
                               amortization=[{"date": "2027-01-10", "amount": 25},
                                             {"date": "2028-01-10", "amount": 25}]))


def test_outstanding_quote_basis_rescales_prices_not_yields():
    s = date(2027, 6, 1)                                   # 75 outstanding
    orig = eng.price_batch([amortizing("ORIGINAL")], [s], 0.09)
    outs = eng.price_batch([amortizing("OUTSTANDING")], [s], 0.09)
    assert outs.dirty[0] == pytest.approx(orig.dirty[0] / 0.75, rel=1e-14)
    assert outs.accrued[0] == pytest.approx(orig.accrued[0] / 0.75, abs=1e-10)
    assert outs.modified[0] == pytest.approx(orig.modified[0], rel=1e-12)
    back = eng.yield_batch([amortizing("OUTSTANDING")], [s], outs.clean)
    assert back.yield_[0] == pytest.approx(0.09, abs=1e-12)


def test_outstanding_quote_basis_oracle_parity():
    b, s = amortizing("OUTSTANDING"), date(2028, 3, 3)    # 50 outstanding
    r = ref.price(b, s, "0.0875")
    e = eng.price_batch([b], [s], 0.0875)
    assert e.dirty[0] == pytest.approx(float(r.dirty), rel=1e-13)
    assert e.accrued[0] == float(r.accrued)


def test_quote_basis_is_identity_without_amortization():
    b0 = Bond.from_dict(dict(bond_id="X", market="IN_CORP", issue_date="2025-01-10",
                             maturity_date="2030-01-10", coupon_rate=0.086))
    b1 = Bond.from_dict({**b0.to_dict(), "quote_basis": "OUTSTANDING"})
    s = date(2027, 6, 1)
    assert eng.price_batch([b0], [s], 0.09).dirty[0] == eng.price_batch([b1], [s], 0.09).dirty[0]
