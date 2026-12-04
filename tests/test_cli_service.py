"""CLI and service layer: every command runs end-to-end, outputs are valid,
bad rows are isolated, and service results are strict-JSON serialisable."""
import json
from datetime import date

import pytest

from bondengine import cli
from bondengine import demand as dm
from bondengine import service as svc
from bondengine.curve import load_curve
from bondengine.io import load_bonds

BONDS = {b.bond_id: b for b in load_bonds(cli.DEFAULTS["bonds"])}
QUOTES = svc.load_quotes(cli.DEFAULTS["quotes"])
CURVE = load_curve(cli.DEFAULTS["curve"])
S = date(2026, 7, 7)


def strict_json(obj):
    return json.dumps(obj, allow_nan=False)   # raises on NaN/inf leaking out


def test_price_quotes_rows_and_isolation():
    rows = svc.price_quotes(BONDS, QUOTES).rows
    assert len(rows) == len(QUOTES)
    good = [r for r in rows if r["error"] is None]
    bad = [r for r in rows if r["error"] is not None]
    assert len(bad) == 2
    assert any("unknown bond_id" in r["error"] for r in bad)
    assert any("redemption" in r["error"] for r in bad)
    for r in good:
        assert r["clean"] is not None and r["yield"] is not None
    callable_row = next(r for r in rows if r["bond_id"] == "BANK-975-2034-CALL" and r["input"] == "price")
    assert callable_row["workout_kind"] == "CALL" and callable_row["yield_to_worst"] < callable_row["yield"]
    strict_json(rows)


def test_quote_validation():
    rows = svc.price_quotes(BONDS, [svc.Quote("GS-718-2033", S, 99.0, 0.07),
                                    svc.Quote("GS-718-2033", None, 99.0),
                                    svc.Quote("GS-718-2033", S)]).rows
    assert "exactly one" in rows[0]["error"]
    assert "settlement" in rows[1]["error"]
    assert "exactly one" in rows[2]["error"]
    with pytest.raises(svc.RequestError):
        svc.parse_quote({"bond_id": "X", "settlement": "not-a-date"})


def test_analytics_rows():
    rows = svc.analytics(BONDS, QUOTES, CURVE)
    ok = [r for r in rows if r["error"] is None]
    assert all(r["z_spread_bp"] is not None and r["key_rate_durations"] for r in ok)
    for r in ok:
        assert sum(r["key_rate_durations"].values()) == pytest.approx(r["effective_duration"], rel=1e-12)
    strict_json(rows)


def test_schedule_profile_bookbuild_elasticity_are_json_safe():
    strict_json(svc.schedule_table(BONDS["GS-718-2033"], S))
    prof = svc.price_yield_profile(BONDS["GS-718-2033"], S, 0.0, 0.15, 31)
    assert len(prof["points"]) == 31
    strict_json(prof)
    bids = dm.load_bids(cli.DEFAULTS["bids"])
    bb = svc.bookbuild(bids, 400, 100, 0.096, "PRO_RATA", 1)
    assert sum(a["allotted"] for a in bb["allotments"]) == pytest.approx(500)
    strict_json(bb)
    el = svc.elasticity_report(BONDS["NBFC-925-2029"], S, bids, [500], n_sims=300)
    assert el["fit"]["elasticity"] < 0
    strict_json(el)


def test_service_request_errors():
    with pytest.raises(svc.RequestError):
        svc.schedule_table(BONDS["GS-718-2033"], date(2040, 1, 1))
    with pytest.raises(svc.RequestError):
        svc.price_yield_profile(BONDS["GS-718-2033"], S, 0.2, 0.1)
    with pytest.raises(svc.RequestError):
        svc.bookbuild([], 0)


@pytest.mark.parametrize("argv", [
    ["price"],
    ["analytics"],
    ["schedule", "GS-718-2033", "--settle", "2026-07-07"],
    ["bookbuild", "--size", "400", "--green-shoe", "100", "--lot", "1"],
    ["elasticity", "NBFC-925-2029", "--settle", "2026-07-07", "--sims", "200"],
])
def test_cli_commands(argv, tmp_path, capsys):
    out = tmp_path / "out.csv"
    assert cli.main(argv + ["--out", str(out)]) == 0
    assert out.exists() and out.stat().st_size > 0
    assert capsys.readouterr().out


def test_cli_generate_then_price_generated(tmp_path, capsys):
    assert cli.main(["generate", "--n", "200", "--seed", "3", "--out", str(tmp_path)]) == 0
    out = tmp_path / "priced.csv"
    assert cli.main(["price", "--bonds", str(tmp_path / "bonds.json"),
                     "--quotes", str(tmp_path / "quotes.csv"), "--out", str(out)]) == 0
    import csv
    priced = list(csv.DictReader(out.open(encoding="utf-8")))
    truth = {r["bond_id"]: float(r["true_yield"]) for r in csv.DictReader((tmp_path / "quotes.csv").open())}
    solved = [r for r in priced if r["yield"]]
    assert len(solved) >= 0.95 * len(priced)
    for r in solved:
        assert float(r["yield"]) == pytest.approx(truth[r["bond_id"]], abs=1e-9)   # recovers generator yields


def test_cli_verify_passes(capsys):
    assert cli.main(["verify", "--n", "40"]) == 0
    assert "PASS" in capsys.readouterr().out


def test_cli_reports_bad_input(capsys):
    assert cli.main(["price", "--bonds", "does/not/exist.json"]) == 2
    assert "error" in capsys.readouterr().err
    with pytest.raises(SystemExit):
        cli.main(["schedule", "NOPE"])
