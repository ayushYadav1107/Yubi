from datetime import date, timedelta

import pytest

from bondengine.calendar import Calendar, Roll

IN = Calendar.named("IN")


def test_loads_holiday_file():
    assert date(2026, 1, 26) in IN.holidays
    assert not IN.is_business_day(date(2026, 10, 2))   # Gandhi Jayanti (Fri)
    assert not IN.is_business_day(date(2026, 10, 3))   # Saturday
    assert IN.is_business_day(date(2026, 10, 1))


def test_following_and_preceding_skip_holiday_and_weekend():
    assert IN.adjust(date(2026, 10, 2), Roll.FOLLOWING) == date(2026, 10, 5)
    assert IN.adjust(date(2026, 10, 2), Roll.PRECEDING) == date(2026, 10, 1)
    assert IN.adjust(date(2026, 10, 2), Roll.UNADJUSTED) == date(2026, 10, 2)


def test_modified_following_stays_in_month():
    assert date(2026, 5, 31).weekday() == 6
    assert IN.adjust(date(2026, 5, 31), Roll.FOLLOWING) == date(2026, 6, 1)
    assert IN.adjust(date(2026, 5, 31), Roll.MODIFIED_FOLLOWING) == date(2026, 5, 29)


def test_modified_preceding_stays_in_month():
    assert date(2026, 8, 1).weekday() == 5
    assert IN.adjust(date(2026, 8, 1), Roll.MODIFIED_PRECEDING) == date(2026, 8, 3)


def test_settlement_t_plus_n():
    assert IN.add_business_days(date(2026, 9, 30), 2) == date(2026, 10, 5)
    assert IN.add_business_days(date(2026, 1, 23), 1) == date(2026, 1, 27)  # skips Republic Day
    assert IN.add_business_days(date(2026, 10, 5), -1) == date(2026, 10, 1)
    assert IN.add_business_days(date(2026, 10, 5), 0) == date(2026, 10, 5)


@pytest.mark.parametrize("roll", list(Roll))
def test_invariant_adjusted_date_is_business_day_and_close(roll):
    d = date(2026, 1, 1)
    for _ in range(730):
        a = IN.adjust(d, roll)
        if roll != Roll.UNADJUSTED:
            assert IN.is_business_day(a)
        assert abs((a - d).days) <= 7
        if IN.is_business_day(d):
            assert a == d  # business days are fixed points
        d += timedelta(days=1)


def test_weekend_only_calendar():
    none = Calendar.named("NONE")
    assert none.is_business_day(date(2026, 1, 26))
