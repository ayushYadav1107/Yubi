"""Zero-coupon yield curves: interpolation, bootstrapping and loading.

Conventions
-----------
* Curve time is ACT/365F years from the valuation (settlement) date.
* Zero rates are continuously compounded: DF(t) = exp(-z(t) * t).
* Outside the node range the zero rate is held flat.

Interpolation choices (trade-offs are part of the design):
* LINEAR_ZERO     simple, local, but forwards are discontinuous (saw-tooth).
* LOG_LINEAR_DF   piecewise-flat forwards: never produces negative forwards
                  from positive DFs; the market-standard "raw" method.
* MONOTONE_CUBIC  Fritsch-Carlson monotone Hermite on zero rates: smooth like
                  a cubic spline but cannot overshoot between nodes, so a
                  monotone input curve stays monotone (natural cubic splines
                  oscillate and can create spurious negative forwards).
"""
from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from datetime import date
from enum import Enum
from pathlib import Path

import numpy as np


class CurveError(ValueError):
    pass


class Interp(str, Enum):
    LINEAR_ZERO = "LINEAR_ZERO"
    LOG_LINEAR_DF = "LOG_LINEAR_DF"
    MONOTONE_CUBIC = "MONOTONE_CUBIC"


def _pchip_slopes(x: np.ndarray, y: np.ndarray) -> np.ndarray:
    """Fritsch-Carlson monotone slopes (weighted harmonic mean of secants)."""
    h = np.diff(x)
    delta = np.diff(y) / h
    m = np.empty_like(y)
    m[0], m[-1] = delta[0], delta[-1]
    for i in range(1, len(x) - 1):
        d0, d1 = delta[i - 1], delta[i]
        if d0 * d1 <= 0:
            m[i] = 0.0                                  # local extremum: flat tangent
        else:
            w1, w2 = 2 * h[i] + h[i - 1], h[i] + 2 * h[i - 1]
            m[i] = (w1 + w2) / (w1 / d0 + w2 / d1)
    # end slopes must not overshoot the adjacent secant
    for i, d in ((0, delta[0]), (-1, delta[-1])):
        if m[i] * d <= 0:
            m[i] = 0.0
        elif abs(m[i]) > 3 * abs(d):
            m[i] = 3 * d
    return m


@dataclass(frozen=True)
class ZeroCurve:
    tenors: np.ndarray            # years, strictly increasing, > 0
    zeros: np.ndarray             # continuously compounded
    interp: Interp = Interp.MONOTONE_CUBIC
    name: str = "curve"
    as_of: date | None = None

    def __post_init__(self) -> None:
        t = np.asarray(self.tenors, dtype=np.float64)
        z = np.asarray(self.zeros, dtype=np.float64)
        if t.ndim != 1 or t.size == 0 or t.shape != z.shape:
            raise CurveError("tenors and zeros must be equal-length 1-D arrays")
        if not (np.all(np.isfinite(t)) and np.all(np.isfinite(z))):
            raise CurveError("curve contains non-finite values")
        if t[0] <= 0 or np.any(np.diff(t) <= 0):
            raise CurveError("tenors must be positive and strictly increasing")
        if np.any(z <= -0.5) or np.any(z >= 1.0):
            raise CurveError("zero rates outside (-50%, 100%) - check units (decimals, not percent)")
        t.flags.writeable = z.flags.writeable = False
        object.__setattr__(self, "tenors", t)
        object.__setattr__(self, "zeros", z)
        object.__setattr__(self, "interp", Interp(self.interp))
        if self.interp == Interp.MONOTONE_CUBIC and t.size > 1:
            object.__setattr__(self, "_slopes", _pchip_slopes(t, z))

    # ------------------------------------------------------------------ queries
    def zero(self, t) -> np.ndarray:
        t = np.asarray(t, dtype=np.float64)
        x, y = self.tenors, self.zeros
        if x.size == 1:
            return np.full_like(t, y[0])
        tc = np.clip(t, x[0], x[-1])
        if self.interp == Interp.LINEAR_ZERO:
            return np.interp(tc, x, y)
        if self.interp == Interp.LOG_LINEAR_DF:
            rt = np.interp(tc, x, y * x)                # ln DF linear in t  <=> flat forwards
            return rt / tc
        m = self.__dict__["_slopes"]
        i = np.clip(np.searchsorted(x, tc, side="right") - 1, 0, x.size - 2)
        h = x[i + 1] - x[i]
        s = (tc - x[i]) / h
        h00, h10 = 2 * s**3 - 3 * s**2 + 1, s**3 - 2 * s**2 + s
        h01, h11 = -2 * s**3 + 3 * s**2, s**3 - s**2
        return h00 * y[i] + h10 * h * m[i] + h01 * y[i + 1] + h11 * h * m[i + 1]

    def df(self, t) -> np.ndarray:
        t = np.asarray(t, dtype=np.float64)
        return np.exp(-self.zero(t) * t)

    def forward(self, t1, t2) -> np.ndarray:
        """Continuously compounded forward rate between t1 < t2."""
        t1, t2 = np.asarray(t1, dtype=np.float64), np.asarray(t2, dtype=np.float64)
        return (self.zero(t2) * t2 - self.zero(t1) * t1) / (t2 - t1)

    def par_yield(self, maturity: float, freq: int = 2) -> float:
        """Par coupon (compounded `freq` times a year) of a bullet bond with
        coupons on a regular grid stepping back from `maturity`."""
        if maturity <= 0:
            raise CurveError("maturity must be positive")
        k = np.arange(math.ceil(maturity * freq - 1e-9))
        times = maturity - k / freq
        times = times[times > 1e-12]
        accrual = np.minimum(np.diff(np.append(0.0, np.sort(times))), 1.0 / freq)
        annuity = float(np.sum(self.df(np.sort(times)) * accrual))
        return (1.0 - float(self.df(maturity))) / annuity

    def shifted(self, bp: float) -> "ZeroCurve":
        return ZeroCurve(self.tenors, self.zeros + bp / 1e4, self.interp, f"{self.name}{bp:+g}bp", self.as_of)

    def to_dict(self) -> dict:
        return {"name": self.name, "as_of": self.as_of.isoformat() if self.as_of else None,
                "interpolation": self.interp.value,
                "points": [{"tenor": float(t), "zero": float(z)} for t, z in zip(self.tenors, self.zeros)]}


# --------------------------------------------------------------------- building
_TENOR = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*([DWMY])\s*$", re.I)


def parse_tenor(v) -> float:
    """'3M' -> 0.25, '10Y' -> 10, '2W' -> 14/365, '30D' -> 30/365, 1.5 -> 1.5."""
    if isinstance(v, (int, float)):
        return float(v)
    m = _TENOR.match(str(v))
    if not m:
        raise CurveError(f"bad tenor {v!r}")
    n, unit = float(m.group(1)), m.group(2).upper()
    return {"D": n / 365.0, "W": 7 * n / 365.0, "M": n / 12.0, "Y": n}[unit]


def bootstrap_par(tenors, par_yields, freq: int = 2, interp: Interp | str = Interp.MONOTONE_CUBIC,
                  name: str = "par-bootstrap", as_of: date | None = None) -> ZeroCurve:
    """Bootstrap zero rates from a par-yield curve.

    Tenors shorter than one coupon period are treated as zero-coupon bills
    (DF = (1 + y/f)^(-f t)).  From the first coupon date on, par yields are
    interpolated onto the regular coupon grid t_k = k/f (monotone cubic for a
    MONOTONE_CUBIC curve, otherwise linear) and

        DF_k = (1 - c_k/f * sum_{j<k} DF_j) / (1 + c_k/f)

    which makes every grid-maturity par bond price exactly 100.
    """
    if freq not in (1, 2, 4, 12):
        raise CurveError(f"par frequency must be 1, 2, 4 or 12, got {freq}")
    x = np.array([parse_tenor(t) for t in tenors], dtype=np.float64)
    c = np.asarray(par_yields, dtype=np.float64)
    if x.size == 0 or x.shape != c.shape or np.any(np.diff(x) <= 0):
        raise CurveError("par tenors must be strictly increasing and match the yields")
    short = x < 1.0 / freq - 1e-12
    out_t = list(x[short])
    out_z = [math.log(1 + y / freq) * freq for y in c[short]]   # (1+y/f)^(-f t) = exp(-z t)
    grid = np.arange(1, math.ceil(x[-1] * freq - 1e-9) + 1) / freq
    # Par yields onto the coupon grid with the curve's own interpolator. Linear par
    # interpolation turns every change of slope at a pillar into a step in the forwards.
    if Interp(interp) is Interp.MONOTONE_CUBIC and x.size > 1:
        cg = ZeroCurve(x, c, Interp.MONOTONE_CUBIC).zero(grid)
    else:
        cg = np.interp(grid, x, c)
    dfs: list[float] = []
    for t, ck in zip(grid, cg):
        df = (1.0 - ck / freq * sum(dfs)) / (1.0 + ck / freq)
        if df <= 0:
            raise CurveError(f"par curve implies non-positive discount factor at {t}y")
        dfs.append(df)
        out_t.append(t)
        out_z.append(-math.log(df) / t)
    return ZeroCurve(np.array(out_t), np.array(out_z), Interp(interp), name, as_of)


def curve_from_dict(d: dict, default_name: str = "curve") -> ZeroCurve:
    """Build a curve from its JSON form:
    {"name", "as_of", "type": "par"|"zero", "frequency": 2, "interpolation",
     "points": [{"tenor": "3M", "rate": 0.0645}, ...]}   (rates in decimals)."""
    try:
        pts = d["points"]
        tenors = [p["tenor"] for p in pts]
        rates = [float(p["rate"]) for p in pts]
        as_of = d.get("as_of") or None
        as_of = date.fromisoformat(as_of) if isinstance(as_of, str) else as_of
        interp = Interp(d.get("interpolation", "MONOTONE_CUBIC"))
        kind = d.get("type", "par")
        freq = int(d.get("frequency", 2))
    except (KeyError, TypeError, ValueError) as e:
        raise CurveError(f"malformed curve: {e}") from e
    name = d.get("name") or default_name
    if kind == "par":
        return bootstrap_par(tenors, rates, freq, interp, name, as_of)
    if kind == "zero":
        return ZeroCurve(np.array([parse_tenor(t) for t in tenors]), np.array(rates), interp, name, as_of)
    raise CurveError(f"unknown curve type {kind!r}")


def load_curve(path: str | Path) -> ZeroCurve:
    try:
        return curve_from_dict(json.loads(Path(path).read_text(encoding="utf-8")), Path(path).stem)
    except CurveError as e:
        raise CurveError(f"{path}: {e}") from e
