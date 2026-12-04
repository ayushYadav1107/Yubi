"""Price elasticity of demand for bonds, and primary-issue book building.

Three connected tools:

1. Book building (primary issuance on an electronic book).  Investors bid
   (yield, amount).  The issuer fills the issue at the lowest yields; the
   yield of the last accepted bid is the *cut-off*.  Ties at the cut-off are
   allotted on yield-time priority (SEBI EBP style) or pro-rata.  The sorted
   book *is* the demand curve: demand at yield y = sum of bids at <= y.

2. Elasticity estimation.  Constant-elasticity demand  Q = A * P^eps
   (ln Q = a + eps ln P + controls) fitted by OLS with heteroskedasticity-
   robust (HC1) standard errors, t-based confidence intervals and R^2.

3. Demand-aware pricing.  Given a fitted curve and an issue size S, the
   clearing price is P* = (S / A)^(1/eps) and the engine turns P* into a
   clearing yield.  Parameter uncertainty is propagated by sampling (a, eps)
   from their estimated covariance and solving all samples in one
   vectorised yield batch.

Bond-side elasticity: the bond's own price elasticity w.r.t. yield is
    E = dlnP/dln y = -ModifiedDuration * y,
and demand elasticity w.r.t. yield follows by the chain rule
    dlnQ/dy = eps * dlnP/dy = -eps * ModifiedDuration.
"""
from __future__ import annotations

import csv
import math
from dataclasses import dataclass, field
from datetime import date
from enum import Enum
from pathlib import Path
from statistics import NormalDist
from typing import Sequence

import numpy as np

from . import engine as eng
from .termsheet import Bond


class DemandError(ValueError):
    pass


# =========================================================== 1. book building
@dataclass(frozen=True)
class Bid:
    bidder: str
    yield_: float          # decimal
    amount: float          # currency units (e.g. INR crore)
    time: int = 0          # arrival sequence / timestamp (lower = earlier)


class AllotmentRule(str, Enum):
    YIELD_TIME = "YIELD_TIME"      # ties at cut-off filled by arrival time
    PRO_RATA = "PRO_RATA"          # ties at cut-off scaled proportionally


@dataclass
class Allotment:
    rule: AllotmentRule
    cutoff_yield: float | None
    allotted: np.ndarray            # aligned with the input bids
    total_allotted: float
    eligible_demand: float          # sum of bids at or below max_yield
    total_bids: float
    issue_size: float
    subscription: float             # total_bids / issue_size
    fully_subscribed: bool
    weighted_avg_yield: float | None   # for multiple-yield (discriminatory) pricing
    notes: list[str] = field(default_factory=list)


def _floor_lot(x: float, lot: float | None) -> float:
    return math.floor(x / lot + 1e-9) * lot if lot else x


def book_build(bids: Sequence[Bid], issue_size: float, green_shoe: float = 0.0,
               max_yield: float | None = None, rule: AllotmentRule | str = AllotmentRule.YIELD_TIME,
               lot_size: float | None = None) -> Allotment:
    """Allot an issue of `issue_size` (+ optional green shoe) from a bid book.

    Invariants (tested):
      * sum(allotted) == min(issue_size + green_shoe, eligible demand)  (in lots)
      * 0 <= allotted_i <= amount_i and allotted is a multiple of lot_size
      * every bid strictly below the cut-off is filled in full, every bid
        above it (or above max_yield) gets nothing
      * the result does not depend on the order bids are passed in
    """
    rule = AllotmentRule(rule)
    if issue_size <= 0 or green_shoe < 0:
        raise DemandError("issue_size must be positive and green_shoe non-negative")
    if lot_size is not None and (lot_size <= 0 or abs((issue_size + green_shoe) / lot_size
                                                      - round((issue_size + green_shoe) / lot_size)) > 1e-9):
        raise DemandError("issue size (incl. green shoe) must be a multiple of lot_size")
    for b in bids:
        if not (b.amount > 0 and math.isfinite(b.yield_) and math.isfinite(b.amount)):
            raise DemandError(f"invalid bid {b}")
        if lot_size and abs(b.amount / lot_size - round(b.amount / lot_size)) > 1e-9:
            raise DemandError(f"bid amount {b.amount} of {b.bidder} is not a multiple of lot_size")

    n = len(bids)
    allotted = np.zeros(n)
    target = issue_size + green_shoe
    eligible = [i for i in range(n) if max_yield is None or bids[i].yield_ <= max_yield + 1e-15]
    eligible.sort(key=lambda i: (bids[i].yield_, bids[i].time, bids[i].bidder, i))
    eligible_demand = float(sum(bids[i].amount for i in eligible))
    notes: list[str] = []
    if max_yield is not None and len(eligible) < n:
        notes.append(f"{n - len(eligible)} bid(s) above the issuer's max yield {max_yield:.4%} rejected")

    filled, cutoff, k = 0.0, None, 0
    while k < len(eligible) and filled < target - 1e-9:
        y = bids[eligible[k]].yield_
        group = []
        while k < len(eligible) and bids[eligible[k]].yield_ == y:
            group.append(eligible[k])
            k += 1
        group_amt = sum(bids[i].amount for i in group)
        cutoff = y
        if filled + group_amt <= target + 1e-9:            # whole yield level fits
            for i in group:
                allotted[i] = bids[i].amount
            filled += group_amt
            continue
        remaining = target - filled                         # marginal level: ration
        if rule == AllotmentRule.YIELD_TIME:                # group already time-sorted
            for i in group:
                take = min(bids[i].amount, remaining)
                allotted[i] = take
                remaining -= take
        else:
            ratio = remaining / group_amt
            for i in group:
                allotted[i] = _floor_lot(bids[i].amount * ratio, lot_size)
            left = round((remaining - sum(allotted[i] for i in group)) / lot_size) if lot_size else 0
            for i in group:                                 # leftover lots by time priority
                if left <= 0:
                    break
                if allotted[i] + lot_size <= bids[i].amount + 1e-9:
                    allotted[i] += lot_size
                    left -= 1
            notes.append(f"cut-off level oversubscribed {group_amt / (target - filled):.2f}x; "
                         f"pro-rata ratio {ratio:.4f}")
        filled = target
        break

    total = float(allotted.sum())
    total_bids = float(sum(b.amount for b in bids))
    wavg = float(sum(allotted[i] * bids[i].yield_ for i in range(n)) / total) if total > 0 else None
    if total < issue_size - 1e-9:
        notes.append(f"under-subscribed: {total:g} of {issue_size:g} raised")
    return Allotment(rule, cutoff, allotted, total, eligible_demand, total_bids, issue_size,
                     total_bids / issue_size, total >= issue_size - 1e-9, wavg, notes)


def demand_schedule(bids: Sequence[Bid]) -> tuple[np.ndarray, np.ndarray]:
    """(distinct yields ascending, cumulative demand at or below each yield)."""
    if not bids:
        return np.empty(0), np.empty(0)
    ys = np.array([b.yield_ for b in bids])
    amts = np.array([b.amount for b in bids])
    order = np.argsort(ys, kind="stable")
    levels, idx = np.unique(ys[order], return_index=True)
    cum = np.cumsum(amts[order])
    ends = np.append(idx[1:], ys.size) - 1
    return levels, cum[ends]


def demand_points(bond: Bond, settlement: date, bids: Sequence[Bid]) -> tuple[np.ndarray, np.ndarray]:
    """Order book -> (clean price, quantity demanded) points for elasticity fitting.
    Note: cumulative points are serially dependent, so OLS standard errors from
    a single book are optimistic; pool several books / trades for inference."""
    ys, qty = demand_schedule(bids)
    prices = eng.price_batch([bond] * ys.size, [settlement] * ys.size, ys).clean
    return prices, qty


def load_bids(path: str | Path) -> list[Bid]:
    """CSV with columns bidder,yield,amount[,time]; yield as decimal (0.0915)."""
    with Path(path).open(newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    try:
        return [Bid(r["bidder"], float(r["yield"]), float(r["amount"]), int(r.get("time") or i))
                for i, r in enumerate(rows)]
    except (KeyError, ValueError) as e:
        raise DemandError(f"{path}: malformed bid file: {e}") from e


# ===================================================== 2. elasticity estimation
def t_quantile(p: float, df: int) -> float:
    """Student-t quantile via the Cornish-Fisher expansion (A&S 26.7.5) around
    the normal quantile; |error| < 1e-3 for df >= 5 (tested against tables).
    Avoids a SciPy dependency for one number."""
    if df < 3:
        raise DemandError("need at least 3 residual degrees of freedom")
    z = NormalDist().inv_cdf(p)
    g1 = (z**3 + z) / 4
    g2 = (5 * z**5 + 16 * z**3 + 3 * z) / 96
    g3 = (3 * z**7 + 19 * z**5 + 17 * z**3 - 15 * z) / 384
    g4 = (79 * z**9 + 776 * z**7 + 1482 * z**5 - 1920 * z**3 - 945 * z) / 92160
    return z + g1 / df + g2 / df**2 + g3 / df**3 + g4 / df**4


@dataclass
class ElasticityFit:
    elasticity: float            # eps = dlnQ / dlnP
    intercept: float             # a = ln A
    se: float                    # HC1 robust standard error of eps
    ci95: tuple[float, float]
    t_stat: float
    r2: float
    n: int
    coef: np.ndarray             # [a, eps, controls...]
    cov: np.ndarray              # HC1 covariance of coef
    resid_std: float

    def quantity(self, price, controls=None) -> np.ndarray:
        x = np.log(np.asarray(price, dtype=np.float64))
        extra = 0.0 if controls is None else float(np.dot(self.coef[2:], controls))
        return np.exp(self.intercept + self.elasticity * x + extra)

    def summary(self) -> dict:
        return {"elasticity": self.elasticity, "se": self.se, "ci95": list(self.ci95),
                "t_stat": self.t_stat, "r2": self.r2, "n": self.n, "intercept": self.intercept,
                "resid_std": self.resid_std}


def fit_elasticity(prices, quantities, controls=None) -> ElasticityFit:
    """OLS of ln Q on [1, ln P, controls] with HC1 robust covariance."""
    p = np.asarray(prices, dtype=np.float64)
    qn = np.asarray(quantities, dtype=np.float64)
    if p.shape != qn.shape or p.ndim != 1:
        raise DemandError("prices and quantities must be 1-D arrays of equal length")
    if np.any(~np.isfinite(p)) or np.any(~np.isfinite(qn)) or np.any(p <= 0) or np.any(qn <= 0):
        raise DemandError("prices and quantities must be finite and positive (log-log model)")
    cols = [np.ones_like(p), np.log(p)]
    if controls is not None:
        c = np.asarray(controls, dtype=np.float64).reshape(p.size, -1)
        cols += [c[:, j] for j in range(c.shape[1])]
    X = np.column_stack(cols)
    y = np.log(qn)
    n, k = X.shape
    if n - k < 3:
        raise DemandError(f"need at least {k + 3} observations, got {n}")
    if np.ptp(X[:, 1]) <= 1e-12:
        raise DemandError("no price variation: elasticity is not identified")
    if np.linalg.matrix_rank(X) < k:
        raise DemandError("regressors are collinear")
    beta, *_ = np.linalg.lstsq(X, y, rcond=None)
    e = y - X @ beta
    xtx_inv = np.linalg.inv(X.T @ X)
    meat = (X * (e**2)[:, None]).T @ X
    cov = xtx_inv @ meat @ xtx_inv * n / (n - k)            # HC1
    se = float(math.sqrt(cov[1, 1]))
    sst = float(np.sum((y - y.mean()) ** 2))
    r2 = 1.0 - float(e @ e) / sst if sst > 0 else 1.0
    tq = t_quantile(0.975, n - k)
    eps = float(beta[1])
    return ElasticityFit(eps, float(beta[0]), se, (eps - tq * se, eps + tq * se),
                         eps / se if se > 0 else math.inf, r2, n, beta, cov,
                         float(math.sqrt(e @ e / (n - k))))


# ==================================================== 3. demand-aware pricing
def clearing_price(fit: ElasticityFit, size: float, controls=None) -> float:
    """Price at which modelled demand equals `size`: ln S = a + eps ln P*."""
    if fit.elasticity >= 0:
        raise DemandError("demand must slope downward (elasticity < 0) to clear an issue")
    if size <= 0:
        raise DemandError("size must be positive")
    extra = 0.0 if controls is None else float(np.dot(fit.coef[2:], controls))
    return math.exp((math.log(size) - fit.intercept - extra) / fit.elasticity)


@dataclass
class ClearingQuote:
    size: float
    price: float
    yield_: float
    yield_ci95: tuple[float, float]
    price_ci95: tuple[float, float]
    samples: int


def clearing_yield(bond: Bond, settlement: date, fit: ElasticityFit, size: float,
                   n_sims: int = 2000, seed: int = 0) -> ClearingQuote:
    """Clearing price/yield for an issue of `size`, with a 95% band from the
    sampling distribution of (a, eps) (controls held at zero)."""
    p_star = clearing_price(fit, size)
    y_star = eng.yield_batch([bond], [settlement], [p_star]).yield_[0]

    rng = np.random.default_rng(seed)
    draws = rng.multivariate_normal(fit.coef[:2], fit.cov[:2, :2], size=n_sims)
    draws = draws[draws[:, 1] < 0]                           # keep downward-sloping draws
    with np.errstate(over="ignore"):
        prices = np.exp((math.log(size) - draws[:, 0]) / draws[:, 1])
    prices = prices[np.isfinite(prices) & (prices > 0)]
    ys = eng.yield_batch([bond] * prices.size, [settlement] * prices.size, prices).yield_
    ys = ys[np.isfinite(ys)]
    if ys.size < 10:
        raise DemandError("demand curve too uncertain to produce a yield band")
    return ClearingQuote(size, p_star, float(y_star),
                         (float(np.percentile(ys, 2.5)), float(np.percentile(ys, 97.5))),
                         (float(np.percentile(prices, 2.5)), float(np.percentile(prices, 97.5))),
                         int(ys.size))


def bond_price_yield_elasticity(modified_duration, yield_) -> np.ndarray:
    """dlnP/dln y = -D_mod * y  (percentage price move per 1% relative yield move)."""
    return -np.asarray(modified_duration) * np.asarray(yield_)


def demand_yield_semi_elasticity(elasticity: float, modified_duration) -> np.ndarray:
    """dlnQ/dy = -eps * D_mod: % change in demand per unit change in yield."""
    return -elasticity * np.asarray(modified_duration)
