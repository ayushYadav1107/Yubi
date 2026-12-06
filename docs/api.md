<div align="center">

<a href="../README.md"><img src="assets/logo.svg" width="28" alt="Parity" align="center" /></a>&nbsp; [**Parity**](../README.md) · [Getting started](getting-started.md) · [Overview](overview.md) · [Architecture](architecture.md) · [Conventions & math](conventions-and-math.md) · [Invariants & tests](invariants-and-testing.md) · [Performance](performance.md) · [CLI](cli.md) · **HTTP API** · [Dashboard](dashboard.md) · [Data formats](data-formats.md) · [Design decisions](design-decisions.md)

</div>

---

# 🌐 HTTP API

> Endpoints, examples, errors, limits and headers.

`src/bondengine/api.py` exposes the service layer over HTTP with FastAPI. Run it with
`python -m bondengine serve` (or `uvicorn bondengine.api:app`). Interactive docs are at
**`/docs`** (Swagger UI) and **`/redoc`**, and the machine-readable schema is at `/openapi.json`.
The dashboard is built against that schema.

## Endpoints

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | Liveness (`{"status": "ok", "version"}`) |
| GET | `/ready` | Readiness: counts of loaded bonds, bids, sample quotes; curve name |
| GET | `/api/v1/meta` | Market presets, every enum (day counts, rolls, stubs, …), default key rates, scenarios, limits — for building client forms |
| GET | `/api/v1/bonds` | All registered term sheets (with `meta`: issuer, rating, sector) |
| GET | `/api/v1/bonds/{id}` | One term sheet (404 if unknown) |
| GET | `/api/v1/bonds/{id}/schedule?settlement=` | Cash-flow schedule; with a settlement date also accrued, ex-coupon flag, receivable flows |
| GET | `/api/v1/bonds/{id}/profile?settlement=&y_min=&y_max=&points=` | Price, modified duration and convexity across a yield range |
| GET | `/api/v1/curve` | Reference curve: pillar zeros + zero / par / 3M-forward / DF sampled every 3M to 30Y, and `source`: the quoted points it was built from |
| POST | `/api/v1/curve` | Bootstrap a custom par curve (or load zeros) and sample it the same way; posting `source` back rebuilds the identical curve |
| GET | `/api/v1/samples/quotes`, `/api/v1/samples/bids` | Sample quotes and order book |
| POST | `/api/v1/price` | Batch pricing: clean price → yield + yield-to-worst, or yield → price, with risk |
| POST | `/api/v1/analytics` | Pricing + Z/G-spread, effective duration/convexity, key-rate durations, scenario P&L (custom curve / key rates optional) |
| POST | `/api/v1/bookbuild` | Allot a primary issue (default: sample order book) |
| POST | `/api/v1/elasticity` | Demand elasticity fit and clearing yields with 95% bands |
| POST | `/api/v1/benchmark` | Run a bounded benchmark (n ≤ 200k) on synthetic bonds |

## Examples

```bash
curl -s localhost:8000/api/v1/price -H 'Content-Type: application/json' -d '{
  "settlement": "2026-07-07",
  "quotes": [{"bond_id": "BANK-975-2034-CALL", "clean_price": 103.25},
             {"bond_id": "NBFC-925-2029", "yield": 0.09}]}'
```
```json
{"summary": {"rows": 2, "ok": 2, "failed": 0, "elapsed_ms": 4.7},
 "rows": [{"bond_id": "BANK-975-2034-CALL", "input": "price", "clean": 103.25, "yield": 0.091489,
           "yield_to_worst": 0.084572, "workout_kind": "CALL", "workout_date": "2029-06-28", "...": "..."},
          {"bond_id": "NBFC-925-2029", "input": "yield", "clean": 100.477479, "...": "..."}]}
```

Price a bond that is not in the registry by sending its term sheet with the request:

```bash
curl -s localhost:8000/api/v1/price -H 'Content-Type: application/json' -d '{
  "bonds": [{"bond_id": "NEW-8-2031", "market": "IN_CORP", "issue_date": "2026-07-07",
             "maturity_date": "2031-07-07", "coupon_rate": 0.08}],
  "quotes": [{"bond_id": "NEW-8-2031", "settlement": "2026-07-07", "clean_price": 99.5}]}'
```

Curve analytics against your own curve and key rates:

```bash
curl -s localhost:8000/api/v1/analytics -H 'Content-Type: application/json' -d '{
  "settlement": "2026-07-07", "quotes": [{"bond_id": "GS-718-2033", "clean_price": 99.10}],
  "curve": {"type": "par", "points": [{"tenor": "1Y", "rate": 0.06}, {"tenor": "10Y", "rate": 0.068}]},
  "key_rates": [2, 5, 10]}'
```

## Behaviour

* **Two kinds of error.**
  * **Request errors** → HTTP **422** with a `detail` message. This covers a malformed body, a
    value out of range, an unknown field, NaN/∞, an invalid term sheet or curve, and a
    settlement date after maturity. The offending input is not echoed back.
  * **Row errors** → HTTP **200**. The bad row carries `error` and every other row is still
    priced. An unknown `bond_id` path parameter is **404**.
* **Limits.** At most `BONDENGINE_MAX_ROWS` quotes per request (default 100,000; more gives
  HTTP 413). Profiles are limited to ≤ 2,001 points and benchmarks to n ≤ 200,000.
* **Headers.**
  * Every response carries `Server-Timing: app;dur=<ms>` and `X-Request-ID`. A valid
    `X-Request-ID` sent by the client is echoed back; otherwise a new one is generated.
  * Responses over 2 KB are gzip-compressed.
  * CORS allows only the origins in `BONDENGINE_CORS_ORIGINS` (default
    `http://localhost:3000`, the dashboard).
* **Reference data** is loaded once at startup and shared read-only by all requests. Paths
  come from `BONDENGINE_BONDS`, `BONDENGINE_CURVE`, `BONDENGINE_BIDS` and `BONDENGINE_QUOTES`
  (defaults: the files in `data/`).
* **Same numbers as the CLI.** Both are thin adapters over `service.py`; a test checks that
  API results equal the service results bit for bit.

---

<table width="100%"><tr>
<td align="left" width="33%">

[← ⌨️ CLI](cli.md)

</td>
<td align="center" width="34%">

[🏠 Home](../README.md) · [📚 All docs](README.md)

</td>
<td align="right" width="33%">

[✨ Dashboard →](dashboard.md)

</td>
</tr></table>
