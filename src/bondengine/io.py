"""Loading term sheets from JSON files."""
from __future__ import annotations

import json
from pathlib import Path

from .termsheet import Bond, TermSheetError

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"
DEFAULTS = {
    "bonds": DATA / "termsheets" / "sample_bonds.json",
    "quotes": DATA / "quotes" / "sample_quotes.csv",
    "curve": DATA / "curves" / "IN_GSEC_PAR.json",
    "bids": DATA / "orderbooks" / "NBFC-925-2029_bids.csv",
}


def load_bonds(path: str | Path) -> list[Bond]:
    """Load a JSON array of term sheets; duplicate bond_ids are rejected."""
    with Path(path).open(encoding="utf-8") as f:
        raw = json.load(f)
    if not isinstance(raw, list):
        raise TermSheetError(f"{path}: expected a JSON array of term sheets")
    bonds = [Bond.from_dict(d) for d in raw]
    ids = [b.bond_id for b in bonds]
    dupes = sorted({i for i in ids if ids.count(i) > 1})
    if dupes:
        raise TermSheetError(f"{path}: duplicate bond_id(s) {dupes}")
    return bonds
