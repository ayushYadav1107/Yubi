"""Seeded synthetic term-sheet generator.

Used for property-based tests, stress workloads and benchmarks.  Every bond
is drawn from the full convention space (all market presets, frequencies,
stub types, EOM on/off, premium redemptions, amortization, call schedules,
zero coupons) so nothing is tuned to a fixed sample.
"""
from __future__ import annotations

import math
import random
from datetime import date, timedelta

from .schedule import build_schedule
from .termsheet import PRESETS, Bond


def random_bond(rng: random.Random, i: int, *, extras: bool = True) -> Bond:
    market = rng.choice(sorted(PRESETS))
    issue = date(2024, 1, 1) + timedelta(days=rng.randrange(0, 1500))
    maturity = issue + timedelta(days=rng.randrange(40, 365 * 15))
    zero = rng.random() < 0.05
    d = dict(
        bond_id=f"SYN{i:06d}",
        market=market,
        issue_date=issue.isoformat(),
        maturity_date=maturity.isoformat(),
        coupon_rate=0.0 if zero else round(rng.uniform(0.0, 0.15), 4),
        frequency=0 if zero else rng.choice([1, 2, 4, 12]),
        stub=rng.choice(["SHORT_FIRST", "LONG_FIRST", "SHORT_LAST", "LONG_LAST"]),
        end_of_month=rng.random() < 0.5,
        redemption_price=rng.choice([100.0, 100.0, 100.0, 102.5]),
    )
    bond = Bond.from_dict(d)
    if not extras or zero:
        return bond

    ends = [p.accrual_end for p in build_schedule(bond)[:-1]]
    if len(ends) >= 3 and rng.random() < 0.2:
        picks = sorted(rng.sample(ends, 2))
        d["amortization"] = [{"date": x.isoformat(), "amount": round(rng.uniform(5, 30), 2)} for x in picks]
    if ends and rng.random() < 0.25:
        picks = sorted(rng.sample(ends, min(len(ends), rng.randint(1, 3))))
        d["calls"] = [{"date": x.isoformat(), "price": round(rng.uniform(100, 103), 2)} for x in picks]
    return Bond.from_dict(d)


def random_bonds(n: int, seed: int = 42, *, extras: bool = True) -> list[Bond]:
    rng = random.Random(seed)  # one generator for the whole stream
    return [random_bond(rng, i, extras=extras) for i in range(n)]


def random_settlement(rng: random.Random, bond: Bond) -> date:
    """A settlement date strictly inside the bond's life."""
    span = (bond.maturity_date - bond.issue_date).days
    return bond.issue_date + timedelta(days=rng.randrange(0, max(1, span - 1)))


def random_bids(rng: random.Random, n: int, *, centre_yield: float = 0.09, dispersion_bp: float = 35.0,
                lot: float = 1.0, max_lots: int = 50, ties: float = 0.25) -> list:
    """An electronic-book bid set: yields around `centre_yield` (in bp steps,
    with deliberate ties at common levels), amounts in whole lots, and arrival
    times in random order."""
    from .demand import Bid  # local: demand imports engine, keep synthetic light

    levels = [round(centre_yield + k / 1e4 * 5, 6) for k in range(-6, 7)]   # 5bp grid for ties
    times = list(range(n))
    rng.shuffle(times)
    bids = []
    for i in range(n):
        if rng.random() < ties:
            y = rng.choice(levels)
        else:
            y = round(centre_yield + rng.gauss(0.0, dispersion_bp) / 1e4, 6)
        amount = lot * max(1, min(max_lots, int(math.ceil(rng.expovariate(1 / (max_lots / 4))))))
        bids.append(Bid(f"INV{i:03d}", y, amount, times[i]))
    return bids
