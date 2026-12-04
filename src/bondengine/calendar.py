"""Business-day calendars and date-roll conventions.

Holidays are data, not code: a calendar is loaded from a CSV of `date,name`
rows so new exchange holiday circulars need no code change.
"""
from __future__ import annotations

import csv
from datetime import date, timedelta
from enum import Enum
from functools import lru_cache
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parents[2] / "data" / "holidays"


class Roll(str, Enum):
    UNADJUSTED = "UNADJUSTED"
    FOLLOWING = "FOLLOWING"
    MODIFIED_FOLLOWING = "MODIFIED_FOLLOWING"
    PRECEDING = "PRECEDING"
    MODIFIED_PRECEDING = "MODIFIED_PRECEDING"


class Calendar:
    def __init__(self, holidays=(), weekend=(5, 6), name: str = "custom"):
        self.name = name
        self.holidays = frozenset(holidays)
        self.weekend = frozenset(weekend)

    @classmethod
    def from_csv(cls, path: str | Path, name: str | None = None) -> "Calendar":
        path = Path(path)
        with path.open(newline="", encoding="utf-8") as f:
            days = [date.fromisoformat(r["date"]) for r in csv.DictReader(f)]
        return cls(days, name=name or path.stem)

    @classmethod
    def named(cls, code: str) -> "Calendar":
        """Built-in calendars: 'NONE' (weekends only) or any CSV in data/holidays."""
        if code.upper() == "NONE":
            return cls(name="NONE")
        return cls.from_csv(DATA_DIR / f"{code.upper()}.csv", name=code.upper())

    def is_business_day(self, d: date) -> bool:
        return d.weekday() not in self.weekend and d not in self.holidays

    def _step(self, d: date, step: int) -> date:
        while not self.is_business_day(d):
            d += timedelta(days=step)
        return d

    def adjust(self, d: date, roll: Roll | str = Roll.FOLLOWING) -> date:
        if not isinstance(roll, Roll):
            roll = Roll(roll)
        if roll == Roll.UNADJUSTED:
            return d
        if roll == Roll.FOLLOWING:
            return self._step(d, 1)
        if roll == Roll.PRECEDING:
            return self._step(d, -1)
        if roll == Roll.MODIFIED_FOLLOWING:
            nd = self._step(d, 1)
            return nd if nd.month == d.month else self._step(d, -1)
        nd = self._step(d, -1)  # MODIFIED_PRECEDING
        return nd if nd.month == d.month else self._step(d, 1)

    def add_business_days(self, d: date, n: int) -> date:
        """T+n settlement: move n business days (n may be negative)."""
        step = 1 if n >= 0 else -1
        for _ in range(abs(n)):
            d = self._step(d + timedelta(days=step), step)
        return d

    def __repr__(self) -> str:
        return f"Calendar({self.name!r}, {len(self.holidays)} holidays)"


@lru_cache(maxsize=None)
def get_calendar(code: str) -> Calendar:
    """Process-wide cached calendar lookup (calendars are immutable)."""
    return Calendar.named(code)
