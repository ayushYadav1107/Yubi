"""HTTP API: contract, parity with the service layer, validation, error
mapping and middleware behaviour."""
import dataclasses
import json
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from bondengine import api
from bondengine import demand as dm
from bondengine import service as svc
from bondengine.curve import load_curve
from bondengine.io import DEFAULTS, load_bonds
from bondengine.termsheet import Bond

S = "2026-07-07"
BONDS = {b.bond_id: b for b in load_bonds(DEFAULTS["bonds"])}
QUOTES = svc.load_quotes(DEFAULTS["quotes"])
V1 = "/api/v1"


@pytest.fixture(scope="module")
def client():
    with TestClient(api.app) as c:
        yield c


def quote_json(q: svc.Quote) -> dict:
    d = {"bond_id": q.bond_id, "settlement": q.settlement.isoformat() if q.settlement else None}
    if q.clean_price is not None:
        d["clean_price"] = q.clean_price
    if q.yield_ is not None:
        d["yield"] = q.yield_
    return d


# ------------------------------------------------------------------ contract
def test_health_ready_meta(client):
    assert client.get("/health").json() == {"status": "ok", "version": api.__version__}
    r = client.get("/ready").json()
    assert r["status"] == "ready" and r["bonds"] == len(BONDS) and r["bids"] == 60
    m = client.get(f"{V1}/meta").json()
    assert "IN_GSEC" in m["markets"] and "ACT/ACT ICMA" in m["day_counts"]
    assert m["allotment_rules"] == ["YIELD_TIME", "PRO_RATA"] and m["scenarios"]


def test_openapi_lists_every_route(client):
    paths = set(client.get("/openapi.json").json()["paths"])
    for p in ("/health", "/ready", "/meta", "/bonds", "/bonds/{bond_id}", "/bonds/{bond_id}/schedule",
              "/bonds/{bond_id}/profile", "/curve", "/samples/quotes", "/samples/bids", "/price",
              "/analytics", "/bookbuild", "/elasticity", "/benchmark"):
        assert p in paths or f"{V1}{p}" in paths, p


def test_termsheet_model_matches_bond_dataclass():
    # guard against the API contract drifting from the domain model
    assert set(api.TermSheet.model_fields) == {f.name for f in dataclasses.fields(Bond)}


def test_bonds_round_trip(client):
    listed = client.get(f"{V1}/bonds").json()
    assert [b["bond_id"] for b in listed] == list(BONDS)
    for d in listed:                                   # API JSON rebuilds the identical Bond
        assert Bond.from_dict({k: v for k, v in d.items() if v is not None}) == BONDS[d["bond_id"]]
    assert client.get(f"{V1}/bonds/NOPE").status_code == 404


# ------------------------------------------------------------------- pricing
def test_price_matches_service_exactly(client):
    r = client.post(f"{V1}/price", json={"quotes": [quote_json(q) for q in QUOTES]})
    assert r.status_code == 200
    body = r.json()
    expected = json.loads(json.dumps(svc.price_quotes(BONDS, QUOTES).rows))
    for got, want in zip(body["rows"], expected):
        for k, v in want.items():
            assert got[k] == v, (got["bond_id"], k)    # bit-identical through the HTTP layer
    s = body["summary"]
    assert (s["rows"], s["failed"]) == (len(QUOTES), 2) and s["ok"] == s["rows"] - s["failed"]


def test_request_level_settlement_and_row_errors(client):
    r = client.post(f"{V1}/price", json={"settlement": S, "quotes": [
        {"bond_id": "GS-718-2033", "clean_price": 99.1},
        {"bond_id": "GS-718-2033", "clean_price": 99.1, "yield": 0.07},
        {"bond_id": "GS-718-2033"},
        {"bond_id": "UNKNOWN", "yield": 0.07}]}).json()["rows"]
    assert r[0]["settlement"] == S and r[0]["error"] is None and r[0]["yield"] == pytest.approx(0.0734293, abs=1e-6)
    assert "exactly one" in r[1]["error"] and "exactly one" in r[2]["error"]
    assert "unknown bond_id" in r[3]["error"]


def test_adhoc_term_sheet(client):
    ts = {"bond_id": "ADHOC-8-2031", "issue_date": S, "maturity_date": "2031-07-07", "coupon_rate": 0.08}
    r = client.post(f"{V1}/price", json={"bonds": [ts], "settlement": S,
                                         "quotes": [{"bond_id": "ADHOC-8-2031", "yield": 0.08}]}).json()
    row = r["rows"][0]
    assert row["error"] is None and row["accrued"] == 0
    assert row["clean"] == pytest.approx(100.0, abs=1e-10)     # street yield = coupon on issue date -> par
    dupes = client.post(f"{V1}/price", json={"bonds": [ts, ts], "quotes": [{"bond_id": "X", "yield": 0.1}]})
    assert dupes.status_code == 422 and "duplicate" in dupes.json()["detail"]
    bad = client.post(f"{V1}/price", json={"bonds": [{**ts, "coupon_rate": "abc"}],
                                           "quotes": [{"bond_id": "X", "yield": 0.1}]})
    assert bad.status_code == 422 and "malformed" in bad.json()["detail"]


@pytest.mark.parametrize("payload", [
    {"quotes": []},                                                        # empty batch
    {"quotes": [{"bond_id": "GS-718-2033", "clean_price": -5}]},          # non-positive price
    {"quotes": [{"bond_id": "GS-718-2033", "yield": 50}]},                # absurd yield
    {"quotes": [{"bond_id": "GS-718-2033", "yeild": 0.07}]},              # typo -> extra field
    {"quotes": [{"bond_id": "GS-718-2033", "settlement": "07/07/2026", "yield": 0.07}]},
])
def test_price_rejects_malformed_requests(client, payload):
    assert client.post(f"{V1}/price", json=payload).status_code == 422


def test_non_finite_numbers_rejected(client):
    raw = b'{"quotes": [{"bond_id": "GS-718-2033", "settlement": "2026-07-07", "clean_price": NaN}]}'
    r = client.post(f"{V1}/price", content=raw, headers={"Content-Type": "application/json"})
    assert r.status_code == 422
    assert "input" not in r.json()["detail"][0]           # inputs are not echoed back


def test_batch_size_limit(client, monkeypatch):
    monkeypatch.setenv("BONDENGINE_MAX_ROWS", "2")
    q = {"bond_id": "GS-718-2033", "settlement": S, "yield": 0.07}
    assert client.post(f"{V1}/price", json={"quotes": [q] * 2}).status_code == 200
    assert client.post(f"{V1}/price", json={"quotes": [q] * 3}).status_code == 413


# ----------------------------------------------------------------- analytics
def test_analytics_krd_sum_and_scenarios(client):
    body = client.post(f"{V1}/analytics", json={"quotes": [quote_json(q) for q in QUOTES]}).json()
    ok = [r for r in body["rows"] if r["error"] is None]
    assert len(ok) == len(QUOTES) - 2
    for r in ok:
        assert sum(r["key_rate_durations"].values()) == pytest.approx(r["effective_duration"], rel=1e-12)
        assert r["scenario_pnl"] and r["pv01"] < 0


def test_custom_zero_curve_shift_moves_z_spread_one_for_one(client):
    base = load_curve(DEFAULTS["curve"])
    pts = lambda bump: [{"tenor": float(t), "rate": float(z) + bump} for t, z in zip(base.tenors, base.zeros)]  # noqa: E731
    quotes = [quote_json(q) for q in QUOTES]

    def z(bump):
        rows = client.post(f"{V1}/analytics", json={"quotes": quotes, "curve": {
            "type": "zero", "interpolation": "MONOTONE_CUBIC", "points": pts(bump)}}).json()["rows"]
        return {r["bond_id"] + r["input"]: r["z_spread_bp"] for r in rows if r["error"] is None}

    z0, z1 = z(0.0), z(0.01)
    assert z0 and z0.keys() == z1.keys()
    for k in z0:      # PCHIP is shift-invariant, so +100bp on zeros is exactly -100bp of Z-spread
        assert z1[k] == pytest.approx(z0[k] - 100.0, abs=1e-6)


def test_analytics_custom_key_rates_and_validation(client):
    q = [{"bond_id": "GS-718-2033", "settlement": S, "clean_price": 99.1}]
    r = client.post(f"{V1}/analytics", json={"quotes": q, "key_rates": [2, 5, 10]}).json()
    assert r["key_rates"] == [2, 5, 10] and list(r["rows"][0]["key_rate_durations"]) == ["2y", "5y", "10y"]
    assert client.post(f"{V1}/analytics", json={"quotes": q, "key_rates": [5, 2]}).status_code == 422


# --------------------------------------------------------------------- curve
def test_reference_curve_reprices_par_pillars(client):
    c = client.get(f"{V1}/curve").json()
    par = {p["tenor"]: p["par"] for p in c["sampled"]}
    for tenor, rate in ((1.0, 0.058), (5.0, 0.062), (10.0, 0.064)):
        assert par[tenor] == pytest.approx(rate, abs=1e-12)          # bootstrap is exact on the grid
    dfs = [p["df"] for p in c["sampled"]]
    assert all(b < a for a, b in zip(dfs, dfs[1:])) and len(dfs) == 120
    # upward-sloping curve: forwards sit above zeros all the way out (no collapse
    # into flat extrapolation at the long end)
    assert all(p["forward_3m"] > p["zero"] for p in c["sampled"][1:])


def test_curve_source_round_trips(client):
    # The editor starts from `source`; posting it back unchanged must rebuild the same curve.
    # (Sampled par at 3M is a coupon-bond par rate, not the quoted bill yield.)
    ref = client.get(f"{V1}/curve").json()
    quoted = json.loads(Path(DEFAULTS["curve"]).read_text(encoding="utf-8"))["points"]
    assert [(p["tenor"], p["rate"]) for p in ref["source"]["points"]] == [(p["tenor"], p["rate"]) for p in quoted]
    rebuilt = client.post(f"{V1}/curve", json=ref["source"]).json()
    assert rebuilt["points"] == ref["points"] and rebuilt["source"]["points"] == ref["source"]["points"]


def test_custom_curve_build_and_errors(client):
    good = {"points": [{"tenor": "1Y", "rate": 0.07}, {"tenor": "5Y", "rate": 0.075}]}
    c = client.post(f"{V1}/curve", json=good).json()
    assert c["name"] == "custom" and c["sampled"][3]["par"] == pytest.approx(0.07, abs=1e-12)
    bad_tenor = {"points": [{"tenor": "1Q", "rate": 0.07}]}
    unsorted = {"points": [{"tenor": "5Y", "rate": 0.07}, {"tenor": "1Y", "rate": 0.07}]}
    pct_units = {"points": [{"tenor": "1Y", "rate": 7.0}]}
    for body in (bad_tenor, unsorted, pct_units):
        assert client.post(f"{V1}/curve", json=body).status_code == 422


# ------------------------------------------------------------------ schedule
def test_schedule_and_profile(client):
    s = client.get(f"{V1}/bonds/INFRA-860-2030-AMORT/schedule", params={"settlement": S}).json()
    assert sum(p["principal"] for p in s["periods"]) == pytest.approx(100.0, abs=1e-9)
    assert any(p["receivable"] for p in s["periods"]) and not all(p["receivable"] for p in s["periods"])
    assert client.get(f"{V1}/bonds/GS-718-2033/schedule", params={"settlement": "2040-01-01"}).status_code == 422
    assert client.get(f"{V1}/bonds/NOPE/schedule").status_code == 404

    prof = client.get(f"{V1}/bonds/GS-718-2033/profile",
                      params={"settlement": S, "y_min": 0.0, "y_max": 0.15, "points": 31}).json()["points"]
    prices = [p["clean"] for p in prof]
    assert len(prices) == 31 and all(b < a for a, b in zip(prices, prices[1:]))   # price falls as yield rises
    assert client.get(f"{V1}/bonds/GS-718-2033/profile",
                      params={"settlement": S, "y_min": 0.2, "y_max": 0.1}).status_code == 422
    assert client.get(f"{V1}/bonds/GS-718-2033/profile",
                      params={"settlement": S, "points": 5000}).status_code == 422


# ------------------------------------------------------------ primary market
def test_bookbuild_default_book_matches_service(client):
    body = {"issue_size": 400, "green_shoe": 100, "max_yield": 0.096, "lot_size": 1}
    r = client.post(f"{V1}/bookbuild", json=body).json()
    want = svc.bookbuild(dm.load_bids(DEFAULTS["bids"]), 400, 100, 0.096, "YIELD_TIME", 1)
    assert r["cutoff_yield"] == want["cutoff_yield"] and r["total_allotted"] == pytest.approx(500)
    assert [a["allotted"] for a in r["allotments"]] == [a["allotted"] for a in want["allotments"]]
    pr = client.post(f"{V1}/bookbuild", json={**body, "rule": "PRO_RATA"}).json()
    assert pr["rule"] == "PRO_RATA" and pr["total_allotted"] == pytest.approx(500)


def test_bookbuild_custom_bids_and_errors(client):
    bids = [{"bidder": "A", "yield": 0.08, "amount": 60, "time": 1},
            {"bidder": "B", "yield": 0.09, "amount": 60, "time": 2}]
    r = client.post(f"{V1}/bookbuild", json={"bids": bids, "issue_size": 100}).json()
    assert r["cutoff_yield"] == 0.09 and [a["allotted"] for a in r["allotments"]] == [60, 40]
    empty = client.post(f"{V1}/bookbuild", json={"bids": [], "issue_size": 100}).json()
    assert empty["total_allotted"] == 0 and not empty["fully_subscribed"] and empty["cutoff_yield"] is None
    assert client.post(f"{V1}/bookbuild", json={"issue_size": 0}).status_code == 422
    assert client.post(f"{V1}/bookbuild", json={"issue_size": 10, "rule": "DUTCH"}).status_code == 422


def test_elasticity(client):
    r = client.post(f"{V1}/elasticity", json={"bond_id": "NBFC-925-2029", "settlement": S,
                                              "sizes": [300, 500], "n_sims": 300})
    assert r.status_code == 200
    e = r.json()
    assert e["fit"]["elasticity"] < 0 and len(e["clearing"]) == 2
    lo, hi = e["clearing"][1]["yield_ci95"]
    assert lo <= e["clearing"][1]["yield"] <= hi
    assert e["clearing"][0]["yield"] < e["clearing"][1]["yield"]       # bigger issue clears at a higher yield
    assert client.post(f"{V1}/elasticity", json={"bond_id": "NOPE", "settlement": S}).status_code == 404


def test_benchmark_small(client):
    r = client.post(f"{V1}/benchmark", json={"n": 1000, "unique_bonds": 100, "latency_samples": 10}).json()
    assert r["instruments"] == 1000 and r["throughput_per_sec"]["price_from_yield"] > 0
    assert client.post(f"{V1}/benchmark", json={"n": 10_000_000}).status_code == 422


# ---------------------------------------------------------------- middleware
def test_request_id_and_timing_headers(client):
    r = client.get("/health", headers={"X-Request-ID": "abc-123"})
    assert r.headers["x-request-id"] == "abc-123" and r.headers["server-timing"].startswith("app;dur=")
    r = client.get("/health", headers={"X-Request-ID": "bad id\twith spaces"})
    assert r.headers["x-request-id"] != "bad id\twith spaces" and len(r.headers["x-request-id"]) == 16


def test_cors(client):
    pre = {"Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "content-type"}
    ok = client.options(f"{V1}/price", headers={"Origin": "http://localhost:3000", **pre})
    assert ok.headers.get("access-control-allow-origin") == "http://localhost:3000"
    evil = client.options(f"{V1}/price", headers={"Origin": "https://evil.example", **pre})
    assert "access-control-allow-origin" not in evil.headers


def test_large_responses_are_gzipped(client):
    r = client.get(f"{V1}/curve", headers={"Accept-Encoding": "gzip"})
    assert r.headers.get("content-encoding") == "gzip"


def test_custom_market_injection():
    m = api.load_market()
    small = dataclasses.replace(m, bonds={"GS-718-2033": m.bonds["GS-718-2033"]})
    with TestClient(api.create_app(small)) as c:
        assert [b["bond_id"] for b in c.get(f"{V1}/bonds").json()] == ["GS-718-2033"]
        assert c.get("/ready").json()["bonds"] == 1
