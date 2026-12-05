# Bond Pricing Engine — Yubi Engineering Campus Challenge (Problem 1)

A **deterministic, high-throughput fixed-income pricing engine** for Indian and international bonds.
It turns term sheets and market quotes into prices, yields, risk, curve spreads and
primary-market demand analytics — and proves its own numbers against an independent
50-digit reference implementation.

| | |
|---|---|
| **Problem** | 1 — High-Precision Bond Pricing Engine |
| **Language / runtime** | Python 3.11+, NumPy 2.4.6 (the engine's only dependency); FastAPI + uvicorn for the HTTP API |
| **Tests** | 1,223 automated tests (unit, edge-case, property/invariant, oracle-parity, statistical calibration, API contract) |
| **Precision** | engine vs 50-digit oracle: dirty price ≤ 3e-14, yield ≤ 4e-13 (`bondengine verify`) |
| **Throughput** | ~2.2M prices/s, ~367k yield solves/s on a laptop in Docker (100k instruments, 1.7M cash flows) |
| **HTTP API** | typed REST API with OpenAPI docs: `python -m bondengine serve` → http://127.0.0.1:8000/docs |
| **Dashboard** | Next.js 16 + React 19 + TypeScript + Tailwind 4 + Recharts: 8 pages, light/dark themes, accessible charts (`web/`) |
| **One command** | `make run`: builds, runs the end-to-end pipeline (7.5 s) and starts API + dashboard |
| **Write-up** | [SUBMISSION.md](SUBMISSION.md): approach, invariants, benchmarks, scaling limits, AI audit log |

---

## Contents
1. [Quick start](#1-quick-start)
2. [What the engine does](#2-what-the-engine-does)
3. [Architecture & execution flow](#3-architecture--execution-flow)
4. [Market conventions supported](#4-market-conventions-supported)
5. [Mathematical formulation](#5-mathematical-formulation)
6. [Invariants & how they are proven](#6-invariants--how-they-are-proven)
7. [Performance](#7-performance)
8. [CLI reference](#8-cli-reference)
9. [HTTP API](#9-http-api)
10. [Dashboard](#10-dashboard)
11. [Data formats](#11-data-formats)
12. [Project layout](#12-project-layout)
13. [Testing](#13-testing)
14. [Design decisions & known limits](#14-design-decisions--known-limits)

---

## 1. Quick start

### One command (Docker)

**Requirements:** Docker with Compose v2, plus `make` (Linux, macOS, WSL or Git Bash).

```bash
make run
```

`make run` does three things:

1. **Builds** both images. Building the dashboard also runs its lint, typecheck and unit
   tests, so an image only exists if they pass.
2. **Runs the end-to-end pipeline** in a container and writes the reports to `./out`. This
   prices the sample book and adds curve analytics, a schedule, book building, elasticity,
   the 50-digit oracle parity check (a failure stops `make run`) and a 50k benchmark.
3. **Starts the API and the dashboard** and waits until both pass their healthchecks:

| | |
|---|---|
| Dashboard | http://localhost:3000 |
| API docs (Swagger) | http://localhost:8000/docs |
| Reports | `./out/` |

Without `make` (for example Windows PowerShell), run the same three steps directly:

```bash
docker compose build
docker compose run --rm demo           # pipeline -> ./out
docker compose up -d --wait api web    # API + dashboard, healthy
```

Measured on the development laptop (16 cores, Docker Desktop):

| Step | Time |
|---|---|
| `make run` with images already built (build check + pipeline + healthy) | **24 s** total: 3 s + 9 s + 12 s |
| End-to-end pipeline (`demo`) on its own | 7.5 s |
| First-ever build, nothing cached | 3–3.5 min on the development connection (~0.8 MB/s) |

Almost all of a first build is downloading about 150 MB of pinned wheels and npm packages.
PyPI's index page for `pydantic_core` alone took about 2 minutes at that speed. The actual
build steps (lint, unit tests, typecheck, Next.js build, image export) take about 15 s, so
on a typical broadband connection the first `make run` finishes in about a minute. To keep
the first `make run` short on a slow link, run `make build` ahead of time.

Other targets: `make test` (all 1,223 Python tests in the image), `make verify` (oracle
parity on 500 random bonds), `make bench` (100k instruments), `make logs`, `make down`,
`make clean`, and `make help` for the full list.

### Out-of-sample and your own data (Docker)

`./out` is mounted into the `demo` container at `/app/out`, and any CLI command can replace
`demo`. Generate an unseen, seeded book (term sheets plus quotes with known true yields) and
price it:

```bash
docker compose run --rm demo generate --n 20000 --seed 7 --out /app/out/oos
docker compose run --rm demo price --bonds /app/out/oos/bonds.json --quotes /app/out/oos/quotes.csv --out /app/out/oos/prices.csv
```

Both commands together take about 25 s. Every one of the 19,946 quotes priced, and the
largest gap between solved and true yield was 1.2e-10. That gap comes from the 10-decimal
prices in the CSV, not the solver.
For your own data, put `bonds.json` and `quotes.csv` (formats in §11) under `./out/mine/` and
pass `--bonds /app/out/mine/bonds.json --quotes /app/out/mine/quotes.csv`.

### Without Docker

**Requirements:** Python 3.11 or newer (Node 22+ for the dashboard).

```bash
python -m pip install -r requirements.txt          # every package pinned, transitive ones included
```

Run the full end-to-end pipeline on the bundled sample data:

```bash
# Linux / macOS
PYTHONPATH=src python -m bondengine demo
```
```powershell
# Windows PowerShell
$env:PYTHONPATH="src"; python -m bondengine demo
```

The demo prints seven sections and writes machine-readable reports to `out/`:

| # | Section | Output file |
|---|---|---|
| 1 | Pricing (price→yield & yield-to-worst, yield→price, bad rows isolated) | `out/prices.csv` |
| 2 | Curve analytics (Z-spread, G-spread, effective duration, key rates, scenarios) | `out/analytics.csv` |
| 3 | Cash-flow schedule of a long-first-stub quarterly bond | `out/schedule_MFI-1050-2029-QTR.csv` |
| 4 | Primary-issue book building (cut-off yield, allotments) | `out/bookbuild.json` |
| 5 | Demand elasticity + clearing yields with confidence bands | `out/elasticity.json` |
| 6 | Oracle parity check (engine vs 50-digit reference) — exits non-zero on failure | — |
| 7 | Throughput benchmark | `out/bench.json` |

Start the HTTP API (interactive docs at http://127.0.0.1:8000/docs):

```bash
PYTHONPATH=src python -m bondengine serve --port 8000
```
```powershell
$env:PYTHONPATH="src"; python -m bondengine serve --port 8000
```

With the API running, start the dashboard (Node 22+) in a second terminal and open http://localhost:3000:

```bash
cd web
npm ci
npm run dev
```

Run the test suites:

```bash
python -m pytest -q              # engine, CLI, API
cd web && npm test               # dashboard unit tests
```

---

## 2. What the engine does

| Capability | Details |
|---|---|
| **Term sheets** | Fixed-rate, zero-coupon, amortising (staggered redemption), callable, premium redemption; validated, immutable `Bond` objects with market presets (`IN_GSEC`, `IN_CORP`, `US_TSY`, `EUROBOND`). |
| **Schedules** | Coupon dates from an anchor grid, short/long first & last stubs, explicit first/penultimate dates, end-of-month rule, holiday rolls, SEBI coupon/redemption-on-holiday rules, record dates (ex-coupon). |
| **Pricing** | Clean/dirty price and accrued interest; yield from price (safeguarded vectorised Newton); yield-to-worst across all call dates; STREET and SEBI-XIRR yield conventions; quote basis per original or per outstanding face. |
| **Risk** | Macaulay & modified duration, convexity, DV01; curve-based effective duration/convexity, key-rate durations, PV01; scenario P&L (parallel, steepeners, flatteners, twist); price–yield profiles. |
| **Curves** | Par-curve bootstrapping; three interpolators (linear zero, log-linear DF, monotone cubic); Z-spread and G-spread solvers. |
| **Demand** | Electronic-book **book building** (yield-time priority or pro-rata, lots, green shoe, max yield); **price elasticity of demand** by log-log OLS with HC1 robust errors; **clearing yield** for an issue size with uncertainty bands. |
| **Verification** | Independent `Decimal`/`Fraction` oracle; parity, determinism and invariant tests; `bondengine verify` re-proves parity on demand. |

---

## 3. Architecture & execution flow

```mermaid
flowchart LR
    subgraph Inputs
        TS[Term sheets JSON]
        Q[Quotes CSV]
        C[Curve JSON]
        B[Bid book CSV]
        H[Holiday calendars CSV]
    end

    subgraph Domain["Domain layer (pure, cached)"]
        DC[daycount.py]
        CAL[calendar.py]
        T[termsheet.py<br/>Bond + presets]
        S[schedule.py<br/>periods, accrued, settlement]
    end

    subgraph Compute["Compute layer"]
        E[engine.py<br/>flatten → Book → NumPy kernels]
        R[reference.py<br/>50-digit oracle]
        CV[curve.py]
        SP[spreads.py<br/>Z/G spread, KRD, scenarios]
        D[demand.py<br/>book build, elasticity]
    end

    SV[service.py<br/>JSON-safe use cases]
    CLI[cli.py<br/>python -m bondengine]
    API[api.py<br/>FastAPI /api/v1 + OpenAPI]
    WEB[web/ Next.js dashboard<br/>same-origin proxy → API]

    TS --> T
    H --> CAL
    DC --> S
    CAL --> S
    T --> S
    S --> E
    S --> R
    C --> CV
    CV --> SP
    E --> SP
    E --> D
    B --> D
    Q --> SV
    E --> SV
    SP --> SV
    D --> SV
    SV --> CLI
    SV --> API
    API -->|JSON over HTTP| WEB
    R -. parity tests / verify .- E
```

### Execution flow of a pricing request

1. **Parse & validate** — `Bond.from_dict` applies the market preset, rejects unknown fields,
   inconsistent dates, percent-instead-of-decimal coupons, bad amortisation/call schedules.
2. **Schedule (cached per bond)** — `build_schedule` generates accrual periods on the coupon
   grid, rolls payment dates on the holiday calendar, computes coupons and principal, and is
   memoised with `lru_cache`.
3. **Flatten (cached per bond × settlement)** — `schedule_arrays` turns the schedule into
   NumPy arrays once; `instrument_flows` slices them for a settlement date into discount
   exponents `t`, cash amounts and curve times `tau` (read-only arrays).
4. **Book** — `build_book` concatenates all instruments into flat arrays
   (`t`, `amount`, `owner`, `tau`) with per-instrument metadata.
5. **Numeric kernel** — one `exp` per flow and one `log1p` per instrument; per-instrument sums
   with `np.bincount(owner, weights)`. Yield solving runs a vectorised, bracketed Newton
   iteration with an active-set that shrinks as instruments converge.
6. **Results** — NaN + error message for bad rows, never an exception for the batch;
   `service.py` converts whole NumPy columns to JSON-safe values (NaN → `null`) for the CLI and the API.
7. **Over HTTP** — `api.py` validates the request with Pydantic (types, ranges, no unknown
   fields, no NaN/∞), calls the same service function, and returns a typed response.
   Whole-request problems are HTTP 422; one bad row only sets that row's `error`.

**Determinism.** `np.bincount` accumulates each instrument's flows sequentially in schedule
order, so an instrument's numbers depend only on its own flows. Results are **bit-identical**
whether a bond is priced alone, inside a 100k batch, or with the batch shuffled — enforced by tests.

---

## 4. Market conventions supported

| Area | Supported |
|---|---|
| Day counts | ACT/360, ACT/365F, ACT/ACT ISDA, ACT/ACT ICMA, **ACT/ACT SEBI** (366 if the coupon period contains 29-Feb), 30/360 (US bond basis, used for G-Secs), 30E/360 |
| Business-day rolls | Unadjusted, Following, Modified Following, Preceding, Modified Preceding; T+n settlement |
| Calendars | Data-driven CSV (`data/holidays/IN.csv` sample); `NONE` = weekends only |
| Coupon frequency | 1, 2, 4, 12; zero-coupon (0) |
| Stubs | Short/long first, short/long last, explicit first & penultimate coupon dates |
| SEBI rules (IN_CORP) | Coupon on holiday → next working day, amount unchanged; redemption on holiday → previous working day with interest only to that day; 15-day record date; XIRR yield |
| Ex-coupon | Record-date window: buyer misses next coupon, accrued interest negative; trading inside the final record window rejected |
| Redemption | Bullet, premium redemption, amortising (on coupon dates), calls (on or between coupon dates, accrued paid at call) |
| Yield conventions | STREET (periodic compounding, ICMA fractional periods; 30/360 bonds measure time in 30/360 days) and SEBI_XIRR (annual compounding on actual/365 to payment dates) |
| Quote basis | Per 100 original face (default) or per 100 outstanding face |

**Market presets** (any explicit field overrides the preset):

| Preset | Frequency | Day count | Calendar | Coupon roll | Maturity roll | Yield | Record days |
|---|---|---|---|---|---|---|---|
| `IN_GSEC` | 2 | 30/360 | IN | Following | Following | STREET | 0 |
| `IN_CORP` | 1 | ACT/ACT SEBI | IN | Following | Preceding (interest to rolled date) | SEBI_XIRR | 15 |
| `US_TSY` | 2 | ACT/ACT ICMA | NONE | Following | Following | STREET | 0 |
| `EUROBOND` | 1 | 30E/360 | NONE | Following | Following | STREET | 0 |

---

## 5. Mathematical formulation

**Price.** For settlement `s` with remaining cash flows `CF_i`:

```
dirty(y) = Σ_i CF_i · (1 + y/m)^(−t_i)          clean = dirty − accrued
```

* **STREET:** `m` = compounding frequency; `t_i = (m/f)·n_i` where `n_i` counts coupon periods
  from `s` to the unadjusted end of the period paying `CF_i`: the remaining fraction of the
  current period, plus 1 per later regular period, plus the day-count measure of later stubs.
  Fractions are measured on notional reference windows (actual days, or 30/360 days for the 30/360 family).
* **SEBI_XIRR:** `m = 1`, `t_i = days(s, payment_date_i) / 365`.

**Risk.** With `D1 = dP/dy`, `D2 = d²P/dy²` computed analytically in the same pass:
`modified = −D1/P`, `macaulay = modified·(1 + y/m)`, `convexity = D2/P`, `DV01 = −D1·1e-4`.

**Yield solver.** Per instrument, a bracket `[lo, hi]` with `PV(lo) ≥ target ≥ PV(hi)` is kept;
a Newton step that leaves the bracket is replaced by bisection, so convergence is guaranteed
because `PV` is strictly decreasing in `y`. First guess: `(C + (F − P)/n) / ((F + P)/2)`.

**Curves & spreads.** Zero rates are continuously compounded on ACT/365F time `τ`;
`PV(s) = Σ CF_i · DF(τ_i) · e^(−s·τ_i)` defines the **Z-spread** `s`.
Curve risk uses closed-form derivatives of `e^(−shift(τ)·τ)`:
effective duration `= Σ wτ / P`, key-rate durations use triangular weights that sum to one,
so **Σ KRD = effective duration** exactly. **G-spread** = yield − benchmark par yield at the
same maturity, compounded like the bond.

**Demand.** Constant-elasticity demand `Q = A·P^ε`, fitted as `ln Q = a + ε ln P (+ controls)`
by OLS with HC1 robust covariance. Clearing price for issue size `S`:
`P* = (S/A)^(1/ε)`; the engine converts `P*` to a yield and a 95% band is obtained by sampling
`(a, ε)` from their covariance and solving all samples in one batch.
The bond's own elasticity is `d ln P / d ln y = −D_mod · y`.

---

## 6. Invariants & how they are proven

| Invariant | Where it is tested |
|---|---|
| Engine = 50-digit oracle (price ≤ 1e-12 rel, risk ≤ 1e-10 rel, yield ≤ 1e-11) on random bonds | `tests/test_engine.py`, `bondengine verify` |
| Closed forms: par bond on coupon date = 100 exactly; street identity between coupons; XIRR hand example; zero-coupon price & duration (to 1e-40) | `tests/test_reference.py` |
| Yield → price → yield round trip (≤ 1e-28 oracle, ≤ 1e-11 engine) | `tests/test_reference.py`, `tests/test_engine.py` |
| Price strictly decreasing and convex in yield | `tests/test_reference.py` |
| Bit-identical results: single vs batch vs shuffled vs repeated | `tests/test_engine.py`, `tests/test_spreads.py` |
| Bad rows never poison a batch | `tests/test_engine.py`, `tests/test_cli_service.py` |
| Schedule: contiguous periods, business-day payments, notional windows cover periods, principal conservation, monotone outstanding (400 random bonds) | `tests/test_schedule.py` |
| Accrued interest: zero at period start, monotone, equals coupon at period end; negative ex-coupon | `tests/test_schedule.py` |
| No day-of-month drift; EOM rule; SEBI holiday & leap-year rules | `tests/test_schedule.py` |
| Σ key-rate durations = effective duration (1e-13); analytic risk = bump-and-reprice | `tests/test_spreads.py` |
| Bootstrapped curve reprices every par bond to 100; monotone cubic never overshoots | `tests/test_curve.py` |
| Book building: allotted = min(size, eligible demand); no over-allotment; whole lots; strict price priority; order-independent (300 random books × 2 rules) | `tests/test_demand.py` |
| 95% elasticity CI has nominal coverage (Monte Carlo, 600 replications) | `tests/test_demand.py` |

---

## 7. Performance

Measured with `bench --n 100000` (100,000 instruments drawn from 20,000 unique synthetic
bonds, 1.74M cash flows, single process) on one Intel Core 13th-gen laptop. The two
columns are the Docker image (`make bench`) and native Windows 11:

| Phase | Docker (Linux, Python 3.12.16) | Native Windows (Python 3.11.9) |
|---|---|---|
| Price from yield (numeric kernel) | **~2,250,000 instruments/s** | ~547,000 instruments/s |
| Yield from price (numeric kernel, ≤ 12 Newton iterations) | **~367,000 instruments/s** | ~72,500 instruments/s |
| Book build, warm caches | 0.28 s per 100k | 0.86 s per 100k |
| Book build, cold (20k new schedules, one-off reference-data cost) | 5.9 s | 31.8 s |
| Single-instrument request latency (in process) | p50 0.17 ms, p99 0.38 ms | p50 1.27 ms, p99 3.3 ms |
| Round-trip yield error (max) | 1.2e-11 | 1.2e-11 |

Both use NumPy 2.4.6 and produce the same numbers. The Linux build is 4–5× faster on the
same hardware, which is why the Docker figures are the headline numbers.

Profiling-driven optimisations (before → after): cached `Bond` hash, memoised coupon grid,
schedule-as-arrays slicing, `exp/log1p` kernel with derivative factors hoisted out of the
per-flow sums, active-set compaction in the solver, approximate-yield first guess —
yield solving went from 22.8k/s to 72.5k/s and warm book build from 4.6 s to 0.86 s.

**Over HTTP** (`uvicorn`, 1 worker, same laptop, gzip on). One `POST /api/v1/price` with
20,000 quotes plus 2,000 ad-hoc term sheets:

| Measurement | Result |
|---|---|
| Warm request, end to end (parse → price → typed response, 7 MB JSON) | ~0.7 s |
| ... of which pricing in the service layer | ~0.25 s |
| First request (cold schedules for 2,000 new bonds) | ~1.4 s |
| Single-quote round trip | p50 1.7 ms, p99 2.6 ms |

Turning NumPy results into JSON one cell at a time used to cost 1.7 s per 20k rows, more than
the pricing itself. `service._col` now converts a whole column at a time (`ndarray.tolist()`,
then NaN → `null`), which brought it down to ~0.1 s.

---

## 8. CLI reference

All commands: `python -m bondengine <command> --help`. Defaults point at the sample data in `data/`.

```bash
# Price quotes (each row gives clean_price OR yield); YTW for price inputs
python -m bondengine price --quotes data/quotes/sample_quotes.csv --out out/prices.csv

# Curve analytics: Z/G-spread, effective duration/convexity, key rates, scenario P&L
python -m bondengine analytics --curve data/curves/IN_GSEC_PAR.json --out out/analytics.csv

# Cash-flow schedule, marking flows the buyer receives from a settlement date
python -m bondengine schedule MFI-1050-2029-QTR --settle 2026-07-07

# Primary issue: 400cr base + 100cr green shoe, max yield 9.60%, 1cr lots
python -m bondengine bookbuild --size 400 --green-shoe 100 --max-yield 0.096 --lot 1 --rule YIELD_TIME

# Demand elasticity from the bid book and clearing yields for several issue sizes
python -m bondengine elasticity NBFC-925-2029 --settle 2026-07-07 --sizes 300,500,650

# Seeded stress dataset (term sheets + quotes with known true yields), then price it
python -m bondengine generate --n 10000 --seed 2026 --out out/generated
python -m bondengine price --bonds out/generated/bonds.json --quotes out/generated/quotes.csv

# Re-prove engine/oracle parity; benchmark
python -m bondengine verify --n 200
python -m bondengine bench --n 100000 --out out/bench.json

# HTTP API
python -m bondengine serve --host 0.0.0.0 --port 8000 --workers 2
```

---

## 9. HTTP API

`src/bondengine/api.py` exposes the service layer over HTTP with FastAPI. Run it with
`python -m bondengine serve` (or `uvicorn bondengine.api:app`). Interactive docs are at
**`/docs`** (Swagger UI) and **`/redoc`**, and the machine-readable schema is at `/openapi.json`.
The dashboard is built against that schema.

### Endpoints

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | Liveness (`{"status": "ok", "version"}`) |
| GET | `/ready` | Readiness: counts of loaded bonds, bids, sample quotes; curve name |
| GET | `/api/v1/meta` | Market presets, every enum (day counts, rolls, stubs, …), default key rates, scenarios, limits — for building client forms |
| GET | `/api/v1/bonds` | All registered term sheets (with `meta`: issuer, rating, sector) |
| GET | `/api/v1/bonds/{id}` | One term sheet (404 if unknown) |
| GET | `/api/v1/bonds/{id}/schedule?settlement=` | Cash-flow schedule; with a settlement date also accrued, ex-coupon flag, receivable flows |
| GET | `/api/v1/bonds/{id}/profile?settlement=&y_min=&y_max=&points=` | Price, modified duration and convexity across a yield range |
| GET | `/api/v1/curve` | Reference curve: pillar zeros + zero / par / 3M-forward / DF sampled every 3M to 30Y |
| POST | `/api/v1/curve` | Bootstrap a custom par curve (or load zeros) and sample it the same way |
| GET | `/api/v1/samples/quotes`, `/api/v1/samples/bids` | Sample quotes and order book |
| POST | `/api/v1/price` | Batch pricing: clean price → yield + yield-to-worst, or yield → price, with risk |
| POST | `/api/v1/analytics` | Pricing + Z/G-spread, effective duration/convexity, key-rate durations, scenario P&L (custom curve / key rates optional) |
| POST | `/api/v1/bookbuild` | Allot a primary issue (default: sample order book) |
| POST | `/api/v1/elasticity` | Demand elasticity fit and clearing yields with 95% bands |
| POST | `/api/v1/benchmark` | Run a bounded benchmark (n ≤ 200k) on synthetic bonds |

### Examples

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

### Behaviour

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

## 10. Dashboard

`web/` is a Next.js 16 (App Router) app in TypeScript, using React 19, Tailwind CSS 4,
shadcn/ui-style components (cva + tailwind-merge) and Recharts. Every number it shows is
computed live by the API. The app only formats and charts results; it does no pricing.

| Page | What it shows |
|---|---|
| **Overview** | KPI tiles, the reference curve (par, zero, 3M forward), Z-spread by bond, the sample book priced with yield-to-worst |
| **Pricer** | One bond: clean price ↔ yield as you type, YTW with workout date, accrued, durations, convexity, DV01. Also the term sheet, price–yield and duration–yield charts with the current quote marked, and the cash-flow schedule (flows the buyer won't receive are faded) |
| **Batch pricing** | Paste CSV or generate a seeded stress set (up to 100k rows) and price it in one request. Shows engine time, round trip, rows/s, an errors-only filter and CSV download |
| **Risk & spreads** | Z/G-spread, effective duration/convexity and PV01 for the book. Per bond: key-rate durations (they sum to effective duration) and P&L for 11 curve scenarios |
| **Yield curve** | Edit par pillars, switch interpolator, shift ±25bp. Compare zero and forward curves with the reference, and reprice the book on your curve to see how its Z-spreads change |
| **Term sheets** | Searchable registry with every convention field, call and amortisation schedules, and the full cash-flow chart |
| **Primary market** | Book building (cut-off, subscription, green shoe, max yield, lots, yield-time vs pro-rata) with the demand curve and per-bidder fills, then the elasticity fit, fitted demand curve and clearing yields with 95% bands |
| **Performance** | Run the engine benchmark (20k–200k instruments) on the server, and measure p50/p95/p99 latency from the browser |

**How it talks to the API.** The browser only calls the dashboard's own origin. Next.js
rewrites `/api/v1/*`, `/api/ready`, `/docs` and `/openapi.json` to `BONDENGINE_API_URL`
(default `http://127.0.0.1:8000`). There is no CORS, and in Docker the API never has to be
exposed. The proxy timeout is raised to 3 minutes so large cold benchmarks finish.

**Design.**
* **Colours** are the validated data-viz palette, with separate light and dark steps that
  pass colour-vision-deficiency checks. Status colours (good/critical) are never reused for
  data series.
* **Charts** follow fixed mark rules: 2px lines, ≤ 24px bars with 4px rounded ends, hairline
  grids, and no dual axes. That is why price and duration are separate charts.
* **Accessibility.** Every chart has a hover tooltip and a **Table** toggle that shows the same
  data as an accessible table.
* **Theme.** It follows the OS preference, with a toggle that is applied before first paint (no flash).
* **States.** Inputs are debounced and the latest request aborts older ones. Loading shows
  skeletons, and an error clears any stale result so old numbers never sit under it.

```bash
cd web
npm run dev          # development (expects the API on :8000)
npm run build        # production build (standalone output for Docker)
npm run lint         # ESLint (next/core-web-vitals + TypeScript)
npm run typecheck    # tsc --noEmit
npm test             # Vitest: CSV parsing, error mapping, axis bounds, formatting
```

---

## 11. Data formats

### Term sheet (JSON array of objects)

| Field | Type | Default | Notes |
|---|---|---|---|
| `bond_id` | string | required | unique |
| `market` | `GENERIC` \| `IN_GSEC` \| `IN_CORP` \| `US_TSY` \| `EUROBOND` | `GENERIC` | preset applied first |
| `issue_date`, `maturity_date` | ISO date | required | |
| `coupon_rate` | decimal | required | `0.0718` = 7.18% |
| `frequency` | 0, 1, 2, 4, 12 | 2 | 0 = zero coupon |
| `day_count` | see §4 | `30/360` | |
| `calendar` | `NONE` or file stem in `data/holidays/` | `NONE` | |
| `payment_roll`, `maturity_roll` | roll convention | `FOLLOWING` | |
| `redemption_accrual_adjusted` | bool | false | interest only to rolled redemption date |
| `end_of_month` | bool | true | |
| `stub` | `SHORT_FIRST` \| `LONG_FIRST` \| `SHORT_LAST` \| `LONG_LAST` | `SHORT_FIRST` | |
| `first_coupon_date`, `penultimate_coupon_date` | ISO date | — | |
| `redemption_price` | per 100 | 100 | |
| `amortization` | `[{date, amount}]` | `[]` | amount per 100 original face, on coupon dates |
| `calls` | `[{date, price}]` | `[]` | price per 100 outstanding |
| `yield_convention` | `STREET` \| `SEBI_XIRR` | `STREET` | |
| `quote_basis` | `ORIGINAL` \| `OUTSTANDING` | `ORIGINAL` | |
| `compounding` | 1, 2, 4, 12 | frequency | STREET compounding override |
| `settlement_days`, `record_days` | int | 1, 0 | |
| `face_value` | number | 100 | reporting only |
| `meta` | object | `{}` | free-form (issuer, rating, sector) |

### Quotes (CSV)
`bond_id,settlement,clean_price,yield` — exactly one of `clean_price` / `yield` per row (yield as decimal).

### Curve (JSON)
```json
{"name": "IN-GSEC-PAR", "as_of": "2026-07-07", "type": "par", "frequency": 2,
 "interpolation": "MONOTONE_CUBIC",
 "points": [{"tenor": "3M", "rate": 0.056}, {"tenor": "10Y", "rate": 0.064}]}
```
`type` is `par` (bootstrapped) or `zero` (continuously compounded zeros). Tenors: `30D`, `2W`, `6M`, `10Y` or years.

### Bid book (CSV)
`bidder,yield,amount,time` — yield as decimal, amount in currency units (e.g. INR crore), `time` = arrival order.

### Holiday calendar (CSV)
`date,name` — one row per holiday. Replace `data/holidays/IN.csv` (sample fixed-date holidays only)
with the exchange's published list; no code change is needed.

---

## 12. Project layout

```
.
├── README.md                  # this file
├── SUBMISSION.md              # technical write-up (challenge template, ≤ 800 words)
├── Makefile                   # make run / demo / up / down / test / verify / bench / clean
├── Dockerfile                 # engine + CLI + API image (python:3.12.16-slim, non-root)
├── docker-compose.yml         # api + web (+ one-shot demo), healthchecks, read-only containers
├── .dockerignore / .gitattributes   # build context; LF endings for Makefile, Dockerfiles, YAML
├── requirements.txt           # exact pins for every package, transitive ones included
├── pyproject.toml             # package metadata, extras [api]/[test], console script, pytest config
├── data/
│   ├── termsheets/sample_bonds.json   # 8 illustrative bonds covering every feature
│   ├── quotes/sample_quotes.csv       # price & yield quotes incl. deliberately bad rows
│   ├── curves/IN_GSEC_PAR.json        # illustrative G-Sec par curve
│   ├── orderbooks/NBFC-925-2029_bids.csv
│   └── holidays/IN.csv
├── src/bondengine/
│   ├── daycount.py      # day-count conventions
│   ├── calendar.py      # holiday calendars, roll conventions, T+n
│   ├── termsheet.py     # Bond model, presets, validation
│   ├── schedule.py      # schedule generation, accrued interest, settlement
│   ├── reference.py     # 50-digit Decimal/Fraction oracle pricer
│   ├── engine.py        # vectorised batch engine and yield solver
│   ├── curve.py         # zero curves, interpolation, bootstrapping
│   ├── spreads.py       # Z/G spread, curve risk, key rates, scenarios
│   ├── demand.py        # book building, elasticity, clearing yields
│   ├── service.py       # JSON-safe application services (CLI/API share these)
│   ├── api.py           # FastAPI app: typed models, routes, middleware
│   ├── cli.py           # command-line interface (incl. `serve`)
│   ├── synthetic.py     # seeded generators (bonds, settlements, bid books)
│   ├── bench.py         # benchmark harness
│   └── io.py            # term-sheet loader, default data paths
├── tests/               # 1,223 Python tests (see §13)
└── web/                 # Next.js dashboard (see §10)
    ├── Dockerfile       # deps → lint/test/build → minimal standalone runtime (node:24.23.0-alpine)
    ├── next.config.ts   # API rewrites, standalone output, proxy timeout
    ├── package.json     # exact-pinned dependencies (+ package-lock.json)
    └── src/
        ├── app/         # one folder per page: page.tsx (metadata) + view.tsx (client UI)
        ├── components/  # ui.tsx (primitives), charts.tsx (chart chrome), shell, schedule chart
        └── lib/         # api.ts (fetch + hooks), types.ts (API contract), format.ts, tests
```

---

## 13. Testing

```bash
python -m pytest -q                 # everything (~10–50 s depending on machine)
python -m pytest -q tests/test_engine.py -k parity
```

| File | Tests | Focus |
|---|---|---|
| `test_daycount.py` | 17 | conventions, SEBI leap rule, additivity |
| `test_calendar.py` | 11 | rolls, T+n, 730-day invariant sweep |
| `test_termsheet.py` | 21 | presets, overrides, 15 validation failures, round trip |
| `test_schedule.py` | 576 | stubs, EOM, SEBI rules, amortisation, calls, accrued, 400-bond property sweep |
| `test_samples.py` | 3 | sample data loads and settles |
| `test_reference.py` | 458 | closed forms to 1e-40, risk vs finite differences, round trips, YTW |
| `test_engine.py` | 17 | oracle parity, bit-level determinism, isolation, solver stress |
| `test_curve.py` | 33 | interpolation properties, bootstrap repricing, validation |
| `test_spreads.py` | 16 | Z-spread closed form, KRD additivity, scenarios, quote basis |
| `test_demand.py` | 30 | allotment invariants, CI coverage, clearing identities |
| `test_cli_service.py` | 13 | every CLI command end-to-end, strict-JSON outputs |
| `test_api.py` | 28 | API = service bit for bit; Z-spread moves exactly −100bp when zeros rise 100bp; validation; 404/413/422 mapping; CORS, gzip, request-ID headers; contract matches the `Bond` model |
| `web/src/lib/lib.test.ts` (Vitest) | 15 | quote CSV parsing, API error messages, axis bounds, formatting, CSV export |

All random data comes from seeded generators, so every run is reproducible. The dashboard
is also checked by `npm run lint`, `npm run typecheck` and `npm run build`.

---

## 14. Design decisions & known limits

**Decisions**
* **Oracle + engine, not one implementation.** The fast path is checked against an
  independent exact-arithmetic implementation, so a numerical bug must be made twice, in two
  number systems, to go unnoticed.
* **Flat cash-flow book + `bincount`.** Batch-first NumPy gives vectorised speed while keeping
  per-instrument summation order fixed — throughput *and* bit-level determinism.
* **Cash amounts quantised to 1e-10 per 100 face**, so binary floating-point noise
  (`0.07 × 100 / 2 = 3.5000000000000004`) never leaks into cash flows.
* **Data-driven conventions.** Holidays and market presets are data; an exchange circular
  needs a CSV change, not a code change.
* **No SciPy.** The one statistical quantile needed is computed with a tested series expansion,
  keeping the dependency surface to NumPy.
* **The API is an adapter, not a second implementation.** The CLI and the API call the same
  `service.py` functions. The engine imports nothing from FastAPI, so it can run without the
  web stack, which is installed only for the `api` extra.
* **Containers are locked down.**
  * Both run as non-root users with read-only root filesystems (`tmpfs` only where a
    process must write) and have healthchecks. Compose starts the dashboard only after the
    API is healthy.
  * Ports bind to `127.0.0.1`.
  * Base images are pinned to exact patch releases, and the API image fails to build if
    `pip check` finds an inconsistent pin set.
  * The dashboard's API address is compiled into its rewrites at build time
    (`BONDENGINE_API_URL` build argument), so the browser never needs to reach the API directly.
* **Typed response models** (`TermSheet`, `PriceRow`, `AnalyticsRow`, …) define the contract
  the dashboard depends on. A test fails if `TermSheet` and the `Bond` dataclass stop matching.

**Known limits**
* Cold start generates schedules in-process (5.9 s in Docker, 31.8 s on native Windows, for a
  20k-bond universe). At larger scale, precompute schedule arrays when a bond is onboarded and
  persist them; [SUBMISSION.md §7](SUBMISSION.md#7-trade-off-analysis--scalability-limits) sizes the 10× case.
* Z-spread on callable bonds is to maturity; an option-adjusted spread needs a short-rate model.
* Floating-rate notes, inflation-linked bonds and sinking funds with random draws are out of scope.
* `data/holidays/IN.csv` holds fixed-date national holidays only; load the exchange calendar for production use.
* Sample bonds, curve and bid book are **illustrative**, not market data.
