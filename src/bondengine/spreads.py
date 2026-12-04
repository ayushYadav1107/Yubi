"""Curve-relative analytics on a flattened Book: Z-spread, G-spread,
effective duration/convexity, key-rate durations and scenario P&L.

All discounting here is on the zero curve with ACT/365F payment times tau:

    PV(s) = sum_i CF_i * DFc(tau_i) * exp(-s * tau_i)

where s is a continuously-compounded spread over the curve (the Z-spread).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Mapping

import numpy as np

from .curve import CurveError, ZeroCurve
from .engine import Book

SPREAD_TOL = 1e-12          # |PV - target| per 100
MAX_ITER = 100
DEFAULT_KEYS = (0.25, 0.5, 1.0, 2.0, 3.0, 5.0, 7.0, 10.0, 15.0, 20.0, 30.0)


def _total(book: Book, w: np.ndarray) -> np.ndarray:
    return np.bincount(book.owner, weights=w, minlength=book.n).astype(np.float64, copy=False)


def curve_weights(book: Book, curve: ZeroCurve) -> np.ndarray:
    """CF_i * DFc(tau_i) per flow (spread-free curve PV contributions)."""
    return book.amount * curve.df(book.tau)


def pv_at_spread(book: Book, w: np.ndarray, spread) -> tuple[np.ndarray, np.ndarray]:
    s = np.broadcast_to(np.asarray(spread, dtype=np.float64), (book.n,))
    e = w * np.exp(-s[book.owner] * book.tau)
    return _total(book, e), -_total(book, e * book.tau)


def price_from_z_spread(book: Book, curve: ZeroCurve, spread) -> dict[str, np.ndarray]:
    pv, _ = pv_at_spread(book, curve_weights(book, curve), spread)
    pv = np.where(book.valid, pv, np.nan)
    return {"dirty": pv, "clean": pv - book.accrued}


@dataclass
class SpreadResult:
    z_spread: np.ndarray
    errors: list[str | None]
    iterations: int


def z_spread(book: Book, curve: ZeroCurve, clean_prices) -> SpreadResult:
    """Solve PV(s) = clean + accrued per instrument (vectorised safeguarded Newton).
    PV is strictly decreasing in s, so a bracket + bisection fallback guarantees
    convergence."""
    n = book.n
    target = np.broadcast_to(np.asarray(clean_prices, dtype=np.float64), (n,)) + book.accrued
    errors = list(book.errors)
    ok = book.valid & np.isfinite(target) & (target > 0)
    for i in np.flatnonzero(book.valid & ~ok):
        errors[i] = f"dirty price {target[i]} must be positive"
    w = curve_weights(book, curve)
    lo, hi = np.full(n, -1.0), np.full(n, 1.0)
    with np.errstate(over="ignore", invalid="ignore"):
        for _ in range(30):                                 # widen until bracketed
            p_lo, p_hi = pv_at_spread(book, w, lo)[0], pv_at_spread(book, w, hi)[0]
            need_lo, need_hi = ok & (p_lo < target), ok & (p_hi > target)
            if not (need_lo.any() or need_hi.any()):
                break
            lo = np.where(need_lo, lo * 2, lo)
            hi = np.where(need_hi, hi * 2, hi)
        unbracketed = ok & ((pv_at_spread(book, w, lo)[0] < target) | (pv_at_spread(book, w, hi)[0] > target))
    for i in np.flatnonzero(unbracketed):
        errors[i] = "z-spread outside solvable range"
    ok &= ~unbracketed

    s = np.zeros(n)
    active = ok.copy()
    it = 0
    with np.errstate(over="ignore", invalid="ignore", divide="ignore"):
        while active.any() and it < MAX_ITER:
            it += 1
            pv, d1 = pv_at_spread(book, w, s)
            f = pv - target
            lo = np.where(active & (f > 0), s, lo)
            hi = np.where(active & (f <= 0), s, hi)
            step = s - f / d1
            inside = (step > lo) & (step < hi) & np.isfinite(step)
            s_new = np.where(inside, step, 0.5 * (lo + hi))
            conv = np.abs(f) <= SPREAD_TOL
            done = conv | (hi - lo <= 1e-15) | (np.abs(s_new - s) <= 1e-15)
            s = np.where(active & ~conv, s_new, s)
            active &= ~done
    s = np.where(ok & ~active, s, np.nan)
    return SpreadResult(s, errors, it)


def _last_tau(book: Book) -> np.ndarray:
    out = np.full(book.n, np.nan)
    if book.owner.size:
        last = np.flatnonzero(np.append(np.diff(book.owner) != 0, True))
        out[book.owner[last]] = book.tau[last]
    return out


def g_spread(book: Book, curve: ZeroCurve, yields) -> np.ndarray:
    """Yield minus the benchmark par yield at the same maturity, with the
    benchmark compounded like the bond (m per year) so the two are comparable."""
    y = np.broadcast_to(np.asarray(yields, dtype=np.float64), (book.n,))
    t_mat = _last_tau(book)
    bench = np.full(book.n, np.nan)
    cache: dict[tuple[float, int], float] = {}
    for i in np.flatnonzero(book.valid & np.isfinite(t_mat) & (t_mat > 0)):
        key = (float(t_mat[i]), int(book.m[i]))       # exact key: rounding would bias the benchmark
        if key not in cache:
            cache[key] = curve.par_yield(key[0], key[1])
        bench[i] = cache[key]
    return y - bench


# ----------------------------------------------------------------------- risk
def _hat(tau: np.ndarray, keys: np.ndarray, k: int) -> np.ndarray:
    """Triangular key-rate bump weight; the K hats sum to 1 everywhere, so the
    key-rate durations add up to the parallel (effective) duration."""
    x = keys
    w = np.zeros_like(tau)
    if k > 0:
        left = (tau >= x[k - 1]) & (tau <= x[k])
        w[left] = (tau[left] - x[k - 1]) / (x[k] - x[k - 1])
    else:
        w[tau <= x[0]] = 1.0
    if k < x.size - 1:
        right = (tau >= x[k]) & (tau <= x[k + 1])
        w[right] = np.maximum(w[right], (x[k + 1] - tau[right]) / (x[k + 1] - x[k]))
    else:
        w[tau >= x[-1]] = 1.0
    return w


@dataclass
class CurveRisk:
    dirty: np.ndarray
    effective_duration: np.ndarray      # -(1/P) dP/dz for a parallel zero-rate shift
    effective_convexity: np.ndarray     # (1/P) d2P/dz2
    key_rate_durations: np.ndarray      # [N, K]; rows sum to effective_duration
    keys: tuple[float, ...]
    pv01: np.ndarray                    # dP for +1bp parallel (first order), per 100


def curve_risk(book: Book, curve: ZeroCurve, z, keys=DEFAULT_KEYS) -> CurveRisk:
    """Curve risk holding the Z-spread fixed, with *analytic* derivatives.

    A zero-rate shift d(tau) multiplies each flow's PV by exp(-d(tau) tau), so
        dP/d(parallel) = -sum w tau,   d2P = sum w tau^2,   dP/d(key k) = -sum w tau hat_k(tau)
    Exact (no bump-size truncation error) and, because the hats sum to one,
    the key-rate durations add up to the effective duration to rounding.
    """
    keys_a = np.asarray(keys, dtype=np.float64)
    if keys_a.ndim != 1 or keys_a.size == 0 or not keys_a[0] > 0 or np.any(np.diff(keys_a) <= 0):
        raise CurveError("key-rate tenors must be positive and strictly increasing")
    zz = np.broadcast_to(np.asarray(z, dtype=np.float64), (book.n,))
    w = curve_weights(book, curve) * np.exp(-zz[book.owner] * book.tau)
    wt = w * book.tau
    p0 = _total(book, w)
    s1 = _total(book, wt)
    eff_dur = s1 / p0
    eff_cvx = _total(book, wt * book.tau) / p0
    krd = np.empty((book.n, keys_a.size))
    for k in range(keys_a.size):
        krd[:, k] = _total(book, wt * _hat(book.tau, keys_a, k)) / p0
    bad = ~book.valid
    for a in (p0, eff_dur, eff_cvx):
        a[bad] = np.nan
    krd[bad] = np.nan
    pv01 = np.where(bad, np.nan, -s1 * 1e-4)
    return CurveRisk(p0, eff_dur, eff_cvx, krd, tuple(float(k) for k in keys_a), pv01)


# ------------------------------------------------------------------- scenarios
ShiftFn = Callable[[np.ndarray], np.ndarray]   # tau (years) -> shift in bp


def _ramp(t: np.ndarray) -> np.ndarray:
    """-25bp at 0y rising linearly to +25bp at 10y, flat outside."""
    return np.clip(5.0 * (t - 5.0), -25.0, 25.0)


STANDARD_SCENARIOS: dict[str, ShiftFn] = {
    "parallel +100bp": lambda t: np.full_like(t, 100.0),
    "parallel +50bp": lambda t: np.full_like(t, 50.0),
    "parallel +25bp": lambda t: np.full_like(t, 25.0),
    "parallel -25bp": lambda t: np.full_like(t, -25.0),
    "parallel -50bp": lambda t: np.full_like(t, -50.0),
    "parallel -100bp": lambda t: np.full_like(t, -100.0),
    # non-parallel moves, linear between 0y and 10y, flat beyond
    "bear steepener (0y +0 / 10y +50)": lambda t: 25.0 + _ramp(t),
    "bear flattener (0y +50 / 10y +0)": lambda t: 25.0 - _ramp(t),
    "bull steepener (0y -50 / 10y -0)": lambda t: -25.0 + _ramp(t),
    "bull flattener (0y -0 / 10y -50)": lambda t: -25.0 - _ramp(t),
    "twist (0y +50 / 10y -50)": lambda t: -2.0 * _ramp(t),
}


def scenario_pnl(book: Book, curve: ZeroCurve, z, scenarios: Mapping[str, ShiftFn] | None = None
                 ) -> dict[str, np.ndarray]:
    """Dirty-price change per 100 under each curve shift, Z-spread held fixed."""
    scenarios = scenarios or STANDARD_SCENARIOS
    zz = np.broadcast_to(np.asarray(z, dtype=np.float64), (book.n,))
    w = curve_weights(book, curve) * np.exp(-zz[book.owner] * book.tau)
    p0 = _total(book, w)
    out = {}
    for name, fn in scenarios.items():
        shift = np.asarray(fn(book.tau), dtype=np.float64) / 1e4
        d = _total(book, w * np.exp(-shift * book.tau)) - p0
        out[name] = np.where(book.valid, d, np.nan)
    return out


def price_yield_profile(book: Book, row: int, yields: np.ndarray) -> np.ndarray:
    """Clean price of one instrument over a grid of yields (for charts)."""
    from .engine import _pv_arrays  # local import: internal kernel
    sel = book.owner == row
    t, a = book.t[sel], book.amount[sel]
    ys = np.asarray(yields, dtype=np.float64)
    owner = np.repeat(np.arange(ys.size), t.size)
    pv, _ = _pv_arrays(np.tile(t, ys.size), np.tile(a, ys.size), owner, ys.size,
                       np.full(ys.size, book.m[row]), ys)
    return pv - book.accrued[row]
