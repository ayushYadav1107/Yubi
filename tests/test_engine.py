"""Vectorised engine: numerical parity with the 50-digit oracle, bit-level
determinism, batch isolation and solver robustness."""
import random
from datetime import date

import numpy as np
import pytest

from bondengine import engine as eng
from bondengine import reference as ref
from bondengine.io import load_bonds
from bondengine.schedule import SettlementError
from bondengine.synthetic import random_bonds, random_settlement


def _cases(n_bonds: int, seed: int):
    rng = random.Random(seed)
    bonds, sets, ys = [], [], []
    for b in random_bonds(n_bonds, seed=seed):
        for _ in range(3):
            s = random_settlement(rng, b)
            try:
                ref.cash_flows(b, s)
            except SettlementError:
                continue
            bonds.append(b); sets.append(s); ys.append(round(rng.uniform(-0.005, 0.25), 6))
    return bonds, sets, np.array(ys)


BONDS, SETS, YIELDS = _cases(150, seed=2026)


# ------------------------------------------------------------- oracle parity
def test_price_and_risk_parity_with_oracle():
    res = eng.price_batch(BONDS, SETS, YIELDS)
    assert all(e is None for e in res.errors)
    for i, (b, s, y) in enumerate(zip(BONDS, SETS, YIELDS)):
        r = ref.price(b, s, repr(float(y)))
        assert res.dirty[i] == pytest.approx(float(r.dirty), rel=1e-12, abs=1e-10)
        assert res.accrued[i] == float(r.accrued)                        # exact: same quantized amount
        assert res.modified[i] == pytest.approx(float(r.modified), rel=1e-10, abs=1e-12)
        assert res.macaulay[i] == pytest.approx(float(r.macaulay), rel=1e-10, abs=1e-12)
        assert res.convexity[i] == pytest.approx(float(r.convexity), rel=1e-9, abs=1e-10)
        assert res.dv01[i] == pytest.approx(float(r.dv01), rel=1e-10, abs=1e-14)


def test_yield_parity_with_oracle():
    clean = eng.price_batch(BONDS, SETS, YIELDS).clean
    res = eng.yield_batch(BONDS, SETS, clean)
    assert all(e is None for e in res.errors)
    # The engine's yield, re-priced by the 50-digit oracle, reproduces the target
    # price.  (Equivalent to comparing solved yields, at 1/10th the oracle cost.)
    for i, (b, s) in enumerate(zip(BONDS, SETS)):
        back = ref.price(b, s, repr(float(res.yield_[i]))).clean
        assert float(back) == pytest.approx(clean[i], abs=1e-9)
    np.testing.assert_allclose(res.yield_, YIELDS, atol=1e-11)          # round trip
    # and spot-check full oracle solves on a slice
    for i in range(0, len(BONDS), 25):
        oracle = float(ref.yield_from_price(BONDS[i], SETS[i], repr(float(clean[i]))))
        assert res.yield_[i] == pytest.approx(oracle, abs=1e-11)


def test_yield_to_worst_parity_with_oracle():
    bonds = load_bonds("data/termsheets/sample_bonds.json") + [b for b in random_bonds(300, seed=5) if b.calls][:40]
    s = date(2026, 7, 7)
    sets = [max(s, b.issue_date) for b in bonds]
    clean = np.array([99.0 + (i % 7) for i in range(len(bonds))])
    res = eng.yield_to_worst_batch(bonds, sets, clean)
    for i, b in enumerate(bonds):
        try:
            w = ref.yield_to_worst(b, sets[i], repr(float(clean[i])))
        except (SettlementError, ValueError):
            assert res.errors[i] is not None
            continue
        assert res.yield_to_worst[i] == pytest.approx(float(w.yield_), abs=1e-11)
        assert res.workout_date[i] == w.date and res.workout_kind[i] == w.kind
        assert res.yield_to_worst[i] <= res.yield_to_maturity[i] + 1e-15


# --------------------------------------------------------------- determinism
def test_single_vs_batch_bit_identical():
    batch = eng.price_batch(BONDS, SETS, YIELDS)
    for i in range(0, len(BONDS), 7):
        one = eng.price_batch([BONDS[i]], [SETS[i]], YIELDS[i:i + 1])
        assert one.dirty[0] == batch.dirty[i]          # exact equality, not approx
        assert one.convexity[0] == batch.convexity[i]


def test_shuffled_batch_bit_identical():
    perm = np.random.default_rng(1).permutation(len(BONDS))
    a = eng.price_batch(BONDS, SETS, YIELDS)
    b = eng.price_batch([BONDS[j] for j in perm], [SETS[j] for j in perm], YIELDS[perm])
    assert np.array_equal(a.dirty[perm], b.dirty)
    clean = a.clean
    ya = eng.yield_batch(BONDS, SETS, clean)
    yb = eng.yield_batch([BONDS[j] for j in perm], [SETS[j] for j in perm], clean[perm])
    assert np.array_equal(ya.yield_[perm], yb.yield_)


def test_repeat_runs_identical_and_cache_immutable():
    a = eng.price_batch(BONDS, SETS, YIELDS)
    b = eng.price_batch(BONDS, SETS, YIELDS)
    assert np.array_equal(a.dirty, b.dirty)
    fl = eng.instrument_flows(BONDS[0], SETS[0])
    with pytest.raises(ValueError):
        fl.amounts[0] = 0.0                               # cached arrays are read-only


# ----------------------------------------------------------- batch isolation
def test_bad_rows_do_not_poison_the_batch():
    gs = load_bonds("data/termsheets/sample_bonds.json")[0]
    bonds = [gs, gs, gs, gs, gs]
    sets = [date(2026, 3, 3), date(2040, 1, 1), date(2026, 3, 3), date(2020, 1, 1), date(2026, 3, 3)]
    res = eng.yield_batch(bonds, sets, np.array([99.0, 99.0, -5.0, 99.0, np.nan]))
    assert res.errors[0] is None and np.isfinite(res.yield_[0])
    assert "redemption" in res.errors[1]
    assert "positive" in res.errors[2]
    assert "before issue" in res.errors[3]
    assert res.errors[4] is not None
    assert np.isnan(res.yield_[1:]).all()
    single = eng.yield_batch([gs], [date(2026, 3, 3)], np.array([99.0]))
    assert single.yield_[0] == res.yield_[0]


def test_yield_below_bound_flagged():
    gs = load_bonds("data/termsheets/sample_bonds.json")[0]
    res = eng.price_batch([gs], [date(2026, 3, 3)], -3.0)
    assert np.isnan(res.dirty[0]) and "below" in res.errors[0]


def test_scalar_broadcast():
    res = eng.price_batch(BONDS[:10], SETS[:10], 0.07)
    assert np.isfinite(res.dirty).all()


# ------------------------------------------------------------ solver stress
@pytest.mark.parametrize("clean", [1.0, 20.0, 60.0, 99.999999, 100.0, 150.0, 400.0])
def test_solver_handles_extreme_prices(clean):
    bonds = [b for b in random_bonds(60, seed=9, extras=False) if b.frequency][:30]
    sets = [b.issue_date for b in bonds]
    res = eng.yield_batch(bonds, sets, clean)
    for i in range(len(bonds)):
        if res.errors[i] is None:
            assert res.clean[i] == pytest.approx(clean, abs=1e-9)
        else:
            assert "implies a yield" in res.errors[i]
    assert res.iterations < eng.MAX_ITER


def test_empty_batch():
    res = eng.price_batch([], [], np.array([]))
    assert res.dirty.size == 0
