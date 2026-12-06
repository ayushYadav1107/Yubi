import json
import math

import numpy as np
import pytest

from bondengine.curve import CurveError, Interp, ZeroCurve, bootstrap_par, load_curve, parse_tenor

NODES_T = np.array([0.25, 0.5, 1, 2, 3, 5, 7, 10, 14, 30], dtype=float)
NODES_Z = np.array([0.055, 0.056, 0.057, 0.059, 0.060, 0.0615, 0.0625, 0.0635, 0.065, 0.068])
FINE = np.linspace(0.01, 40, 4001)


@pytest.mark.parametrize("interp", list(Interp))
def test_nodes_are_reproduced_exactly(interp):
    c = ZeroCurve(NODES_T, NODES_Z, interp)
    np.testing.assert_allclose(c.zero(NODES_T), NODES_Z, rtol=0, atol=1e-15)


@pytest.mark.parametrize("interp", list(Interp))
def test_flat_extrapolation(interp):
    c = ZeroCurve(NODES_T, NODES_Z, interp)
    assert c.zero(0.01) == pytest.approx(NODES_Z[0], abs=1e-15)
    assert c.zero(60.0) == pytest.approx(NODES_Z[-1], abs=1e-15)


@pytest.mark.parametrize("interp", list(Interp))
def test_monotone_input_gives_monotone_curve_and_positive_forwards(interp):
    c = ZeroCurve(NODES_T, NODES_Z, interp)
    z = c.zero(FINE)
    assert np.all(np.diff(z) >= -1e-15)
    assert np.all(np.diff(c.df(FINE)) < 0)                     # DF strictly decreasing
    assert np.all(c.forward(FINE[:-1], FINE[1:]) > 0)


def test_monotone_cubic_never_overshoots_neighbours():
    # a hump that a natural cubic spline would overshoot
    t = np.array([1.0, 2.0, 3.0, 4.0, 5.0])
    z = np.array([0.05, 0.05, 0.08, 0.08, 0.08])
    c = ZeroCurve(t, z, Interp.MONOTONE_CUBIC)
    fine = np.linspace(1, 5, 801)
    zz = c.zero(fine)
    assert zz.min() >= 0.05 - 1e-15 and zz.max() <= 0.08 + 1e-15
    assert np.all(np.diff(zz) >= -1e-15)


def test_log_linear_df_has_piecewise_flat_forwards():
    c = ZeroCurve(NODES_T, NODES_Z, Interp.LOG_LINEAR_DF)
    for a, b in zip(NODES_T[:-1], NODES_T[1:]):
        node_fwd = (NODES_Z[NODES_T == b][0] * b - NODES_Z[NODES_T == a][0] * a) / (b - a)
        inner = np.linspace(a, b, 7)
        np.testing.assert_allclose(c.forward(inner[:-1], inner[1:]), node_fwd, rtol=1e-10)


def test_single_node_curve_is_flat():
    c = ZeroCurve(np.array([5.0]), np.array([0.07]))
    np.testing.assert_allclose(c.zero(FINE), 0.07)
    assert c.df(2.0) == pytest.approx(math.exp(-0.14), abs=1e-16)


@pytest.mark.parametrize("interp", list(Interp))
def test_bootstrap_reprices_par_curve(interp):
    tenors = ["3M", "6M", "1Y", "2Y", "3Y", "5Y", "7Y", "10Y", "14Y", "30Y"]
    pars = [0.056, 0.057, 0.058, 0.0595, 0.0605, 0.062, 0.063, 0.064, 0.0655, 0.0685]
    c = bootstrap_par(tenors, pars, freq=2, interp=interp)
    grid = np.arange(1, 61) / 2
    x = [parse_tenor(t) for t in tenors]
    if interp == Interp.MONOTONE_CUBIC:
        expected = ZeroCurve(np.array(x), np.array(pars), interp).zero(grid)
    else:
        expected = np.interp(grid, x, pars)
    got = np.array([c.par_yield(t, 2) for t in grid])
    np.testing.assert_allclose(got, expected, rtol=0, atol=1e-13)   # every par bond prices to 100
    for t, p in zip(x[2:], pars[2:]):                                 # quoted pillars exactly
        assert c.par_yield(t, 2) == pytest.approx(p, abs=1e-13)
    # 3M bill: DF = (1 + y/2)^(-0.5)
    assert c.df(0.25) == pytest.approx((1 + 0.056 / 2) ** (-0.5), abs=1e-15)


def test_bootstrapped_forwards_have_no_steps_at_pillars():
    # Linear par interpolation made the sample curve's 3M forward jump 11bp at the 14Y
    # pillar; monotone-cubic par interpolation keeps month-on-month moves small.
    c = load_curve("data/curves/IN_GSEC_PAR.json")
    t = np.arange(0.5, 30 + 1e-9, 1 / 12)
    f = c.forward(t - 0.25, t)
    assert np.abs(np.diff(f)).max() < 5e-4
    assert np.all(f > c.zero(t))                                       # upward curve


def test_bootstrap_rejects_inverted_into_negative_df():
    with pytest.raises(CurveError, match="non-positive"):
        bootstrap_par(["1Y", "2Y", "30Y"], [0.05, 0.9, 0.95], freq=1)


@pytest.mark.parametrize("freq", [0, 3, -2])
def test_bootstrap_rejects_bad_frequency(freq):
    with pytest.raises(CurveError, match="frequency"):
        bootstrap_par(["1Y", "2Y"], [0.05, 0.06], freq=freq)


@pytest.mark.parametrize(
    "tenors,zeros,msg",
    [([1, 1], [0.05, 0.05], "increasing"), ([0, 1], [0.05, 0.05], "positive"),
     ([1, 2], [5.0, 6.0], "percent"), ([1, 2], [0.05, float("nan")], "non-finite"),
     ([1, 2, 3], [0.05, 0.06], "equal-length")],
)
def test_invalid_curves_rejected(tenors, zeros, msg):
    with pytest.raises(CurveError, match=msg):
        ZeroCurve(np.array(tenors, float), np.array(zeros, float))


@pytest.mark.parametrize("v,years", [("3M", 0.25), ("10Y", 10.0), ("2W", 14 / 365), ("30D", 30 / 365),
                                     (1.5, 1.5), (" 18m ", 1.5)])
def test_parse_tenor(v, years):
    assert parse_tenor(v) == pytest.approx(years)


def test_parse_tenor_rejects_garbage():
    with pytest.raises(CurveError):
        parse_tenor("ten years")


def test_load_sample_curve_and_zero_type(tmp_path):
    c = load_curve("data/curves/IN_GSEC_PAR.json")
    assert c.as_of.isoformat() == "2026-07-07"
    assert c.par_yield(10.0, 2) == pytest.approx(0.064, abs=1e-12)
    p = tmp_path / "z.json"
    p.write_text(json.dumps({"type": "zero", "points": [{"tenor": "1Y", "rate": 0.06}, {"tenor": "5Y", "rate": 0.07}]}))
    z = load_curve(p)
    assert z.zero(1.0) == pytest.approx(0.06)
    p.write_text(json.dumps({"type": "swap", "points": [{"tenor": "1Y", "rate": 0.06}]}))
    with pytest.raises(CurveError, match="unknown curve type"):
        load_curve(p)


def test_shifted_curve_is_parallel():
    c = ZeroCurve(NODES_T, NODES_Z)
    np.testing.assert_allclose(c.shifted(25).zero(FINE) - c.zero(FINE), 0.0025, atol=1e-15)
