import json
from datetime import date
from pathlib import Path

import pytest

from bondengine.io import load_bonds
from bondengine.schedule import build_schedule, settle
from bondengine.termsheet import TermSheetError

SAMPLES = Path(__file__).resolve().parents[1] / "data" / "termsheets" / "sample_bonds.json"


def test_all_sample_term_sheets_build_and_settle():
    bonds = load_bonds(SAMPLES)
    assert len(bonds) >= 8
    for b in bonds:
        s = build_schedule(b)
        assert sum(p.principal for p in s) == pytest.approx(b.redemption_price, abs=1e-6)
        st = settle(b, max(b.issue_date, date(2026, 6, 1)))
        assert st.flows


def test_staggered_redemption_sample():
    b = next(b for b in load_bonds(SAMPLES) if b.bond_id == "INFRA-860-2030-AMORT")
    s = build_schedule(b)
    assert s[-1].principal == pytest.approx(33.34, abs=1e-9)


def test_duplicate_ids_rejected(tmp_path):
    raw = json.loads(SAMPLES.read_text(encoding="utf-8"))
    p = tmp_path / "dup.json"
    p.write_text(json.dumps(raw + raw[:1]), encoding="utf-8")
    with pytest.raises(TermSheetError, match="duplicate"):
        load_bonds(p)
