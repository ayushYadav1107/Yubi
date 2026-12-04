import math
import random
from datetime import date

import numpy as np
import pytest

from bondengine import demand as dm
from bondengine import engine as eng
from bondengine.demand import AllotmentRule, Bid, DemandError
from bondengine.io import load_bonds
from bondengine.synthetic import random_bids

NCD = next(b for b in load_bonds("data/termsheets/sample_bonds.json") if b.bond_id == "NBFC-925-2029")
S = date(2026, 7, 7)


# ================================================================ book building
def test_simple_book_cutoff_and_full_fills():
    bids = [Bid("A", 0.0900, 40, 0), Bid("B", 0.0910, 30, 1), Bid("C", 0.0920, 50, 2), Bid("D", 0.0930, 20, 3)]
    a = dm.book_build(bids, issue_size=100)
    assert a.cutoff_yield == 0.0920
    assert a.allotted.tolist() == [40, 30, 30, 0]          # C rationed, D above cut-off
    assert a.fully_subscribed and a.total_allotted == 100
    assert a.subscription == pytest.approx(1.4)
    assert a.weighted_avg_yield == pytest.approx((40 * .09 + 30 * .091 + 30 * .092) / 100)


def test_yield_time_priority_at_cutoff():
    bids = [Bid("late", 0.092, 50, 9), Bid("early", 0.092, 50, 1), Bid("cheap", 0.090, 40, 5)]
    a = dm.book_build(bids, issue_size=100, rule="YIELD_TIME")
    assert a.allotted.tolist() == [10, 50, 40]


def test_pro_rata_at_cutoff_with_lots():
    bids = [Bid("A", 0.092, 30, 2), Bid("B", 0.092, 50, 1), Bid("C", 0.092, 20, 3), Bid("D", 0.090, 30, 0)]
    a = dm.book_build(bids, issue_size=80, rule="PRO_RATA", lot_size=1)
    # 50 to ration across 100 at the cut-off -> 15 / 25 / 10
    assert a.allotted.tolist() == [15, 25, 10, 30]
    a = dm.book_build(bids, issue_size=77, rule="PRO_RATA", lot_size=1)
    # 47/100: floors 14,23,9 = 46 -> 1 leftover lot by time priority -> B
    assert a.allotted.tolist() == [14, 24, 9, 30]


def test_undersubscribed_and_max_yield_and_green_shoe():
    bids = [Bid("A", 0.090, 30, 0), Bid("B", 0.095, 30, 1), Bid("C", 0.099, 60, 2)]
    a = dm.book_build(bids, issue_size=100, max_yield=0.096)
    assert a.allotted.tolist() == [30, 30, 0]
    assert not a.fully_subscribed and a.cutoff_yield == 0.095
    assert any("under-subscribed" in n for n in a.notes) and any("max yield" in n for n in a.notes)
    g = dm.book_build(bids, issue_size=50, green_shoe=50)
    assert g.total_allotted == 100 and g.cutoff_yield == 0.099


def test_empty_book():
    a = dm.book_build([], issue_size=10)
    assert a.cutoff_yield is None and a.total_allotted == 0 and not a.fully_subscribed


@pytest.mark.parametrize("kw,msg", [
    (dict(issue_size=0), "positive"),
    (dict(issue_size=10, lot_size=3), "multiple of lot_size"),
])
def test_book_build_validation(kw, msg):
    with pytest.raises(DemandError, match=msg):
        dm.book_build([Bid("A", 0.09, 6, 0)], **kw)


def test_rejects_bad_bids():
    with pytest.raises(DemandError):
        dm.book_build([Bid("A", float("nan"), 5)], 5)
    with pytest.raises(DemandError):
        dm.book_build([Bid("A", 0.09, -5)], 5)
    with pytest.raises(DemandError, match="lot_size"):
        dm.book_build([Bid("A", 0.09, 2.5)], 5, lot_size=1)


BOOKS = [(random_bids(random.Random(s), 40, lot=1.0), s) for s in range(300)]


@pytest.mark.parametrize("rule", list(AllotmentRule))
def test_allotment_invariants_random_books(rule):
    for bids, s in BOOKS:
        rng = random.Random(s)
        size = float(rng.randint(10, 800))
        green = float(rng.choice([0, 0, 25]))
        max_y = rng.choice([None, 0.0905])
        a = dm.book_build(bids, size, green, max_y, rule, lot_size=1.0)
        target = size + green
        assert a.total_allotted == pytest.approx(min(target, a.eligible_demand), abs=1e-9)
        for b, x in zip(bids, a.allotted):
            assert -1e-12 <= x <= b.amount + 1e-12
            assert abs(x - round(x)) < 1e-9                         # whole lots
            if max_y is not None and b.yield_ > max_y:
                assert x == 0
            if a.cutoff_yield is not None and b.yield_ > a.cutoff_yield:
                assert x == 0
            if a.cutoff_yield is not None and b.yield_ < a.cutoff_yield and (max_y is None or b.yield_ <= max_y):
                assert x == b.amount                                 # strictly better bids filled in full
        # permutation invariance
        perm = list(range(len(bids)))
        rng.shuffle(perm)
        a2 = dm.book_build([bids[i] for i in perm], size, green, max_y, rule, lot_size=1.0)
        assert np.array_equal(a2.allotted, a.allotted[perm])
        assert a2.cutoff_yield == a.cutoff_yield


def test_demand_schedule_is_monotone():
    bids, _ = BOOKS[0]
    ys, q = dm.demand_schedule(bids)
    assert np.all(np.diff(ys) > 0) and np.all(np.diff(q) > 0)
    assert q[-1] == pytest.approx(sum(b.amount for b in bids))


def test_demand_points_are_downward_sloping_in_price():
    bids, _ = BOOKS[1]
    p, q = dm.demand_points(NCD, S, bids)
    assert np.all(np.diff(p) < 0) and np.all(np.diff(q) > 0)   # lower price -> more demand


def test_load_sample_bid_file():
    bids = dm.load_bids("data/orderbooks/NBFC-925-2029_bids.csv")
    assert len(bids) >= 40
    a = dm.book_build(bids, 500, lot_size=1)
    assert a.fully_subscribed


# ============================================================ elasticity
@pytest.mark.parametrize("df,table", [(5, 2.5706), (10, 2.2281), (20, 2.0860), (30, 2.0423), (120, 1.9799)])
def test_t_quantile_matches_tables(df, table):
    assert dm.t_quantile(0.975, df) == pytest.approx(table, abs=1e-3)


def test_exact_recovery_without_noise():
    p = np.linspace(95, 105, 30)
    q = 500 * (p / 100) ** -12.5
    fit = dm.fit_elasticity(p, q)
    assert fit.elasticity == pytest.approx(-12.5, abs=1e-9)
    assert fit.r2 == pytest.approx(1.0, abs=1e-12)
    assert fit.quantity(100.0) == pytest.approx(500.0, rel=1e-9)


def test_controls_are_partialled_out():
    rng = np.random.default_rng(1)
    p = rng.uniform(95, 105, 200)
    rating = rng.integers(0, 2, 200)                   # e.g. AAA vs AA dummy
    q = np.exp(3.0 - 8.0 * np.log(p) + 0.7 * rating + rng.normal(0, 0.05, 200))
    fit = dm.fit_elasticity(p, q, controls=rating)
    assert fit.elasticity == pytest.approx(-8.0, abs=0.3)
    assert fit.coef[2] == pytest.approx(0.7, abs=0.03)


def test_robust_ci_has_nominal_coverage():
    """Monte Carlo calibration: the 95% HC1 interval should cover the true
    elasticity ~95% of the time under heteroskedastic noise."""
    rng = np.random.default_rng(2026)
    true_eps, hits, reps = -10.0, 0, 600
    for _ in range(reps):
        p = rng.uniform(96, 104, 150)
        noise = rng.normal(0, 0.05 + 0.15 * (p - 96) / 8)     # variance grows with price
        q = np.exp(50.0 + true_eps * np.log(p) + noise)
        lo, hi = dm.fit_elasticity(p, q).ci95
        hits += lo <= true_eps <= hi
    cover = hits / reps
    assert abs(cover - 0.95) < 3 * math.sqrt(0.95 * 0.05 / reps)   # within 3 binomial sigma


@pytest.mark.parametrize("p,q,msg", [
    ([100, 101, 102], [10, 9, 8], "observations"),
    ([100] * 10, list(range(1, 11)), "no price variation"),
    ([100, -1, 102, 103, 104], [1, 2, 3, 4, 5], "positive"),
    ([100, 101], [1, 2, 3], "equal length"),
])
def test_fit_validation(p, q, msg):
    with pytest.raises(DemandError, match=msg):
        dm.fit_elasticity(p, q)


# ======================================================= demand-aware pricing
def synthetic_fit(eps=-15.0, base=600.0, n=80, seed=0):
    rng = np.random.default_rng(seed)
    p = rng.uniform(97, 104, n)
    q = base * (p / 100) ** eps * np.exp(rng.normal(0, 0.04, n))
    return dm.fit_elasticity(p, q)


def test_clearing_price_identity():
    fit = synthetic_fit()
    for size in (300.0, 600.0, 900.0):
        p = dm.clearing_price(fit, size)
        assert fit.quantity(p) == pytest.approx(size, rel=1e-12)


def test_bigger_issue_needs_lower_price_higher_yield():
    fit = synthetic_fit()
    quotes = [dm.clearing_yield(NCD, S, fit, size, n_sims=500, seed=1) for size in (300, 600, 900)]
    assert quotes[0].price > quotes[1].price > quotes[2].price
    assert quotes[0].yield_ < quotes[1].yield_ < quotes[2].yield_
    for qt in quotes:
        assert qt.yield_ci95[0] < qt.yield_ < qt.yield_ci95[1]
        back = eng.price_batch([NCD], [S], qt.yield_).clean[0]
        assert back == pytest.approx(qt.price, abs=1e-9)                # engine-consistent


def test_clearing_band_is_deterministic_and_narrows_with_data():
    a = dm.clearing_yield(NCD, S, synthetic_fit(n=40), 600, n_sims=800, seed=7)
    b = dm.clearing_yield(NCD, S, synthetic_fit(n=40), 600, n_sims=800, seed=7)
    assert a.yield_ci95 == b.yield_ci95
    big = dm.clearing_yield(NCD, S, synthetic_fit(n=2000), 600, n_sims=800, seed=7)
    assert big.yield_ci95[1] - big.yield_ci95[0] < a.yield_ci95[1] - a.yield_ci95[0]


def test_upward_sloping_demand_rejected():
    p = np.linspace(95, 105, 20)
    fit = dm.fit_elasticity(p, 10 * p)
    with pytest.raises(DemandError, match="slope downward"):
        dm.clearing_price(fit, 100)


def test_bond_and_demand_yield_elasticities():
    r = eng.price_batch([NCD], [S], 0.09)
    e = dm.bond_price_yield_elasticity(r.modified[0], 0.09)
    # finite-difference check of dlnP/dln y on the dirty price
    h = 1e-6
    up = eng.price_batch([NCD], [S], 0.09 * (1 + h)).dirty[0]
    dn = eng.price_batch([NCD], [S], 0.09 * (1 - h)).dirty[0]
    assert e == pytest.approx((math.log(up) - math.log(dn)) / (2 * h), rel=1e-6)
    assert dm.demand_yield_semi_elasticity(-15.0, r.modified[0]) == pytest.approx(15.0 * r.modified[0])
