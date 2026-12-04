"""Term-sheet model.

A `Bond` is an immutable, validated description of a fixed-rate instrument.
Market *presets* (IN_GSEC, IN_CORP, US_TSY, EUROBOND) bundle the conventions
of a market; any explicit field in the term sheet overrides the preset.

All monetary amounts are expressed per 100 of original face value; the
`face_value` field is only used to scale results to a real notional.
"""
from __future__ import annotations

from dataclasses import dataclass, field, fields
from datetime import date
from enum import Enum
from typing import Any

from .calendar import DATA_DIR, Roll
from .daycount import DayCount


class TermSheetError(ValueError):
    """Raised when a term sheet is internally inconsistent."""


class Stub(str, Enum):
    SHORT_FIRST = "SHORT_FIRST"
    LONG_FIRST = "LONG_FIRST"
    SHORT_LAST = "SHORT_LAST"
    LONG_LAST = "LONG_LAST"


class YieldConvention(str, Enum):
    # Periodic compounding at the coupon frequency, fractional first period
    # measured in coupon periods (ICMA / street convention).
    STREET = "STREET"
    # Annual compounding on actual/365 times to each cash flow
    # (SEBI-mandated XIRR yield for Indian corporate bonds).
    SEBI_XIRR = "SEBI_XIRR"


class QuoteBasis(str, Enum):
    # Prices / accrued per 100 of ORIGINAL face (engine default).
    ORIGINAL = "ORIGINAL"
    # Per 100 of face still OUTSTANDING after partial redemptions
    # (how partly-redeemed / amortising paper is usually quoted).
    OUTSTANDING = "OUTSTANDING"


VALID_FREQUENCIES = (0, 1, 2, 4, 12)

PRESETS: dict[str, dict[str, Any]] = {
    "GENERIC": {},
    # Government of India dated securities (RBI): semi-annual, 30/360, T+1.
    "IN_GSEC": dict(frequency=2, day_count="30/360", calendar="IN", payment_roll="FOLLOWING",
                    maturity_roll="FOLLOWING", yield_convention="STREET", settlement_days=1),
    # SEBI-listed corporate bonds: actual/actual (366 if Feb 29 in period),
    # coupon on holiday -> next working day (amount unchanged), redemption on
    # holiday -> previous working day with interest only up to that day,
    # XIRR yield, 15-day record date, T+1.
    "IN_CORP": dict(frequency=1, day_count="ACT/ACT SEBI", calendar="IN", payment_roll="FOLLOWING",
                    maturity_roll="PRECEDING", redemption_accrual_adjusted=True,
                    yield_convention="SEBI_XIRR", settlement_days=1, record_days=15),
    "US_TSY": dict(frequency=2, day_count="ACT/ACT ICMA", calendar="NONE", payment_roll="FOLLOWING",
                   maturity_roll="FOLLOWING", yield_convention="STREET", settlement_days=1),
    "EUROBOND": dict(frequency=1, day_count="30E/360", calendar="NONE", payment_roll="FOLLOWING",
                     maturity_roll="FOLLOWING", yield_convention="STREET", settlement_days=2),
}


@dataclass(frozen=True)
class CallOption:
    date: date
    price: float  # per 100 of outstanding face


@dataclass(frozen=True)
class Amortization:
    date: date
    amount: float  # principal repaid, per 100 of original face


@dataclass(frozen=True)
class Bond:
    bond_id: str
    issue_date: date
    maturity_date: date
    coupon_rate: float                      # annual, decimal (0.0718 = 7.18%)
    frequency: int = 2                      # 0 = zero coupon
    day_count: DayCount = DayCount.THIRTY_360
    face_value: float = 100.0               # notional denomination (reporting only)
    redemption_price: float = 100.0         # per 100 face at final maturity
    calendar: str = "NONE"
    payment_roll: Roll = Roll.FOLLOWING
    maturity_roll: Roll = Roll.FOLLOWING
    redemption_accrual_adjusted: bool = False
    end_of_month: bool = True
    stub: Stub = Stub.SHORT_FIRST
    first_coupon_date: date | None = None
    penultimate_coupon_date: date | None = None
    amortization: tuple[Amortization, ...] = ()
    calls: tuple[CallOption, ...] = ()
    yield_convention: YieldConvention = YieldConvention.STREET
    quote_basis: QuoteBasis = QuoteBasis.ORIGINAL
    compounding: int | None = None          # street-yield compounding; default = frequency (or 1)
    settlement_days: int = 1
    record_days: int = 0                    # calendar days before a coupon when the bond goes ex
    market: str = "GENERIC"
    meta: dict = field(default_factory=dict, compare=False, hash=False)

    def __post_init__(self) -> None:
        def fail(msg: str) -> None:
            raise TermSheetError(f"{self.bond_id}: {msg}")

        if not self.bond_id:
            raise TermSheetError("bond_id is required")
        if self.maturity_date <= self.issue_date:
            fail("maturity_date must be after issue_date")
        if self.frequency not in VALID_FREQUENCIES:
            fail(f"frequency must be one of {VALID_FREQUENCIES}")
        if not 0.0 <= self.coupon_rate < 1.0:
            fail("coupon_rate must be a decimal in [0, 1)")
        if self.frequency == 0 and self.coupon_rate != 0.0:
            fail("zero-coupon bonds (frequency 0) must have coupon_rate 0")
        if self.face_value <= 0 or self.redemption_price <= 0:
            fail("face_value and redemption_price must be positive")
        if self.settlement_days < 0 or self.record_days < 0:
            fail("settlement_days and record_days must be non-negative")
        if self.compounding is not None and self.compounding not in VALID_FREQUENCIES[1:]:
            fail("compounding must be 1, 2, 4 or 12")
        if self.calendar.upper() != "NONE" and not (DATA_DIR / f"{self.calendar.upper()}.csv").exists():
            fail(f"unknown calendar {self.calendar!r}")
        for name in ("first_coupon_date", "penultimate_coupon_date"):
            d = getattr(self, name)
            if d is not None and not self.issue_date < d < self.maturity_date:
                fail(f"{name} must lie strictly between issue and maturity")
        if (self.first_coupon_date and self.penultimate_coupon_date
                and self.first_coupon_date > self.penultimate_coupon_date):
            fail("first_coupon_date after penultimate_coupon_date")
        if self.frequency == 0 and (self.first_coupon_date or self.penultimate_coupon_date):
            fail("zero-coupon bonds cannot have coupon dates")

        prev = self.issue_date
        total = 0.0
        for a in self.amortization:
            if not prev < a.date < self.maturity_date:
                fail("amortization dates must be strictly increasing and inside (issue, maturity)")
            if a.amount <= 0:
                fail("amortization amounts must be positive")
            prev, total = a.date, total + a.amount
        if total >= 100.0 - 1e-9:
            fail("amortization must leave principal outstanding at maturity (sum < 100)")

        prev = self.issue_date
        for c in self.calls:
            if not prev < c.date <= self.maturity_date:
                fail("call dates must be strictly increasing and inside (issue, maturity]")
            if c.price <= 0:
                fail("call prices must be positive")
            prev = c.date

    def __hash__(self) -> int:
        # Bonds key every schedule/flow cache; the generated dataclass hash
        # re-hashes ~25 fields per lookup.  Immutable -> compute once.
        h = self.__dict__.get("_hash")
        if h is None:
            h = hash(tuple(getattr(self, f.name) for f in fields(self) if f.compare))
            object.__setattr__(self, "_hash", h)
        return h

    # ------------------------------------------------------------------ helpers
    @property
    def months_per_period(self) -> int:
        return 12 // self.frequency if self.frequency else 0

    @property
    def compounding_frequency(self) -> int:
        """Compounding used by the STREET yield convention."""
        return self.compounding or self.frequency or 1

    # --------------------------------------------------------------- (de)serialise
    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Bond":
        """Build a Bond from a JSON-style dict, applying the market preset first."""
        data = dict(data)
        market = str(data.get("market", "GENERIC")).upper()
        if market not in PRESETS:
            raise TermSheetError(f"unknown market preset {market!r}; choose from {sorted(PRESETS)}")
        merged: dict[str, Any] = {**PRESETS[market], **data, "market": market}

        allowed = {f.name for f in fields(cls)}
        unknown = set(merged) - allowed
        if unknown:
            raise TermSheetError(f"unknown term-sheet fields: {sorted(unknown)}")
        try:
            for k in ("issue_date", "maturity_date", "first_coupon_date", "penultimate_coupon_date"):
                if isinstance(merged.get(k), str):
                    merged[k] = date.fromisoformat(merged[k])
            enums = {"day_count": DayCount, "payment_roll": Roll, "maturity_roll": Roll,
                     "stub": Stub, "yield_convention": YieldConvention, "quote_basis": QuoteBasis}
            for k, enum in enums.items():
                if k in merged:
                    merged[k] = enum(merged[k])
            merged["amortization"] = tuple(
                Amortization(_as_date(a["date"]), float(a["amount"])) for a in merged.get("amortization", ())
            )
            merged["calls"] = tuple(
                CallOption(_as_date(c["date"]), float(c["price"])) for c in merged.get("calls", ())
            )
            for k in ("coupon_rate", "face_value", "redemption_price"):
                if k in merged:
                    merged[k] = float(merged[k])
        except (KeyError, TypeError, ValueError) as e:
            raise TermSheetError(f"{data.get('bond_id', '?')}: malformed field: {e}") from e
        return cls(**merged)

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for f in fields(self):
            v = getattr(self, f.name)
            if isinstance(v, Enum):
                v = v.value
            elif isinstance(v, date):
                v = v.isoformat()
            elif f.name == "amortization":
                v = [{"date": a.date.isoformat(), "amount": a.amount} for a in v]
            elif f.name == "calls":
                v = [{"date": c.date.isoformat(), "price": c.price} for c in v]
            out[f.name] = v
        return out


def _as_date(v: Any) -> date:
    return v if isinstance(v, date) else date.fromisoformat(v)
