from datetime import date

import pytest

from bondengine.calendar import Roll
from bondengine.daycount import DayCount
from bondengine.termsheet import Bond, TermSheetError, YieldConvention


def base(**kw):
    d = dict(bond_id="T1", issue_date="2026-01-15", maturity_date="2031-01-15", coupon_rate=0.07)
    d.update(kw)
    return d


def test_preset_applies_market_conventions():
    b = Bond.from_dict(base(market="IN_CORP"))
    assert b.frequency == 1
    assert b.day_count == DayCount.ACT_ACT_SEBI
    assert b.maturity_roll == Roll.PRECEDING
    assert b.redemption_accrual_adjusted is True
    assert b.yield_convention == YieldConvention.SEBI_XIRR
    assert b.record_days == 15
    assert b.calendar == "IN"


def test_explicit_fields_override_preset():
    b = Bond.from_dict(base(market="IN_GSEC", frequency=4, record_days=3))
    assert (b.frequency, b.record_days, b.day_count) == (4, 3, DayCount.THIRTY_360)


def test_market_is_case_insensitive():
    assert Bond.from_dict(base(market="in_gsec")).market == "IN_GSEC"


def test_round_trip_dict():
    d = base(market="IN_CORP", amortization=[{"date": "2029-01-15", "amount": 30}],
             calls=[{"date": "2030-01-15", "price": 101}])
    b = Bond.from_dict(d)
    assert Bond.from_dict(b.to_dict()) == b


@pytest.mark.parametrize(
    "override,msg",
    [
        (dict(maturity_date="2025-01-01"), "maturity_date must be after"),
        (dict(coupon_rate=-0.01), "coupon_rate"),
        (dict(coupon_rate=7.0), "coupon_rate"),          # percent instead of decimal
        (dict(frequency=3), "frequency"),
        (dict(frequency=0), "zero-coupon"),               # coupon 7% with freq 0
        (dict(market="MOON"), "unknown market"),
        (dict(colour="blue"), "unknown term-sheet fields"),
        (dict(calendar="XX"), "unknown calendar"),
        (dict(first_coupon_date="2032-01-01"), "first_coupon_date"),
        (dict(issue_date="not-a-date"), "malformed"),
        (dict(amortization=[{"date": "2028-01-15", "amount": 60}, {"date": "2029-01-15", "amount": 40}]),
         "sum < 100"),
        (dict(amortization=[{"date": "2029-01-15", "amount": 10}, {"date": "2028-01-15", "amount": 10}]),
         "strictly increasing"),
        (dict(calls=[{"date": "2030-01-15", "price": 0}]), "call prices"),
        (dict(calls=[{"date": "2035-01-15", "price": 100}]), "call dates"),
        (dict(day_count="ACT/999"), "malformed"),
    ],
)
def test_validation_rejects_bad_term_sheets(override, msg):
    with pytest.raises(TermSheetError, match=msg):
        Bond.from_dict(base(**override))


def test_bond_is_hashable_and_meta_ignored():
    a = Bond.from_dict(base(meta={"issuer": "A"}))
    b = Bond.from_dict(base(meta={"issuer": "B"}))
    assert a == b and hash(a) == hash(b)


def test_compounding_default():
    assert Bond.from_dict(base()).compounding_frequency == 2
    z = Bond.from_dict(base(coupon_rate=0.0, frequency=0))
    assert z.compounding_frequency == 1
    assert Bond(bond_id="Z", issue_date=date(2026, 1, 1), maturity_date=date(2027, 1, 1),
                coupon_rate=0.0, frequency=0, compounding=2).compounding_frequency == 2
