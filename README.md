<div align="center">

<img src="docs/assets/logo.svg" width="84" alt="Parity logo" />

# Parity

### High-precision bond pricing, proven to the last digit

A **deterministic, high-throughput fixed-income engine** for Indian and international bonds.<br/>
Term sheets and market quotes in; prices, yields, risk, curve spreads and primary-market demand out.<br/>
Every number is checked against an independent **50-digit reference implementation**.

<sub>Yubi Engineering Campus Challenge · Problem 1: High-Precision Bond Pricing Engine</sub><br/>
<sub>Python package and CLI: <code>bondengine</code> · dashboard: <code>web/</code></sub>

<br/>

![Python](https://img.shields.io/badge/Python-3.12-3776AB?style=for-the-badge&logo=python&logoColor=white)
![NumPy](https://img.shields.io/badge/NumPy-2.4.6-013243?style=for-the-badge&logo=numpy&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.165-009688?style=for-the-badge&logo=fastapi&logoColor=white)
![Next.js](https://img.shields.io/badge/Next.js-16-000000?style=for-the-badge&logo=nextdotjs&logoColor=white)
![React](https://img.shields.io/badge/React-19-149ECA?style=for-the-badge&logo=react&logoColor=white)
![TypeScript](https://img.shields.io/badge/TypeScript-5.9-3178C6?style=for-the-badge&logo=typescript&logoColor=white)
![Tailwind CSS](https://img.shields.io/badge/Tailwind-4-06B6D4?style=for-the-badge&logo=tailwindcss&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?style=for-the-badge&logo=docker&logoColor=white)

![Tests](https://img.shields.io/badge/tests-1%2C225%20passed-22c55e?style=flat-square)
![Oracle parity](https://img.shields.io/badge/oracle%20parity-50%20digits-8b5cf6?style=flat-square)
![Throughput](https://img.shields.io/badge/throughput-2.25M%20prices%2Fs-f59e0b?style=flat-square)
![Deterministic](https://img.shields.io/badge/results-bit--identical-06b6d4?style=flat-square)
![One command](https://img.shields.io/badge/run-make%20run-6366f1?style=flat-square)

**[Get started](docs/getting-started.md)** · **[Architecture](docs/architecture.md)** · **[Math](docs/conventions-and-math.md)** · **[Invariants](docs/invariants-and-testing.md)** · **[Benchmarks](docs/performance.md)** · **[API](docs/api.md)** · **[Dashboard](docs/dashboard.md)** · **[Write-up](SUBMISSION.md)**

<br/>

<img src="docs/screenshots/overview-dark.png" alt="Parity dashboard: market overview, dark theme" width="100%" />

</div>

<br/>

<table>
  <tr>
    <td width="33%" valign="top">
      <h3>🎯 Exact</h3>
      Engine vs 50-digit <code>Decimal</code> oracle on random bonds over every convention:
      dirty price within <b>3e-14</b>, yield within <b>4e-13</b>.
    </td>
    <td width="33%" valign="top">
      <h3>⚡ Fast</h3>
      <b>2.25M</b> prices/s and <b>367k</b> yield solves/s on one laptop core, over a flat
      NumPy cash-flow book of 1.74M flows.
    </td>
    <td width="33%" valign="top">
      <h3>🔁 Deterministic</h3>
      Bit-identical results whether a bond is priced alone, in a 100k batch, shuffled or
      repeated. Enforced by tests.
    </td>
  </tr>
  <tr>
    <td valign="top">
      <h3>🏛️ Real conventions</h3>
      SEBI ACT/ACT and XIRR, ICMA, ISDA, 30/360, holiday rolls, stubs, record dates, calls,
      amortisation, premium redemption.
    </td>
    <td valign="top">
      <h3>📈 Market &amp; demand</h3>
      Par-curve bootstrapping, Z/G-spreads, analytic key-rate durations, scenario P&amp;L,
      book building and price elasticity of demand.
    </td>
    <td valign="top">
      <h3>🚀 Production-shaped</h3>
      Typed REST API, Next.js dashboard, hardened containers, pinned dependencies, and
      <code>make run</code> end to end in ~25 s.
    </td>
  </tr>
</table>

| | |
|---|---|
| **Language / runtime** | Python 3.11+, NumPy 2.4.6 (the engine's only dependency); FastAPI + uvicorn for the HTTP API |
| **Tests** | 1,225 Python tests (unit, edge-case, property/invariant, oracle-parity, statistical calibration, API contract) + 15 dashboard tests |
| **Precision** | engine vs 50-digit oracle: dirty price ≤ 3e-14, yield ≤ 4e-13 (`bondengine verify`) |
| **Throughput** | ~2.25M prices/s, ~367k yield solves/s on a laptop in Docker (100k instruments, 1.74M cash flows) |
| **HTTP API** | typed REST API with OpenAPI docs: `python -m bondengine serve` → http://127.0.0.1:8000/docs |
| **Dashboard** | Next.js 16 + React 19 + TypeScript + Tailwind 4 + Recharts: 8 pages, command palette, light/dark themes, accessible charts (`web/`) |
| **One command** | `make run`: builds, runs the end-to-end pipeline (7.5 s) and starts API + dashboard |
| **Write-up** | [SUBMISSION.md](SUBMISSION.md): approach, invariants, benchmarks, scaling limits, AI audit log |


---

## 🚀 Run it

Requirements: Docker with Compose v2 (and `make` on Linux, macOS, WSL or Git Bash).

```bash
make run
```

This builds both images (the dashboard only builds if its lint, tests and typecheck pass), runs the
end-to-end pipeline on the sample data with the 50-digit oracle parity check, and starts the API and
dashboard once they are healthy. About 25 s when the images are cached.

| | |
|---|---|
| Dashboard | http://localhost:3000 |
| API docs (Swagger) | http://localhost:8000/docs |
| Reports | `./out/` |

No `make` (for example Windows PowerShell)? One command still builds and runs the whole pipeline:

```bash
docker compose run --rm --build demo
```

Timings, out-of-sample data, and running without Docker: **[Getting started →](docs/getting-started.md)**

---

## 📚 Documentation

| | Page | What's inside |
|---|---|---|
| 🚀 | [**Getting started**](docs/getting-started.md) | One-command Docker run, out-of-sample data, running without Docker |
| 🧭 | [**Overview**](docs/overview.md) | Capabilities at a glance: term sheets, schedules, pricing, risk, curves, demand |
| 🏗️ | [**Architecture**](docs/architecture.md) | Layers, the pricing pipeline, and one request end to end |
| 📐 | [**Conventions & math**](docs/conventions-and-math.md) | Day counts, calendars, SEBI rules, presets; price, risk, yield solver, curves, demand |
| ✅ | [**Invariants & tests**](docs/invariants-and-testing.md) | What is guaranteed, how the oracle proves it, and the 1,225-test suite |
| ⚡ | [**Performance**](docs/performance.md) | Throughput, latency, Docker vs native, profiling wins, HTTP numbers |
| ⌨️ | [**CLI**](docs/cli.md) | Every command: price, analytics, schedule, bookbuild, elasticity, verify, bench, serve |
| 🌐 | [**HTTP API**](docs/api.md) | Endpoints, examples, errors, limits and headers |
| ✨ | [**Dashboard**](docs/dashboard.md) | Screenshots, the eight pages, how it talks to the API, design rules |
| 🗃️ | [**Data formats**](docs/data-formats.md) | Term sheets, quotes, curves, bid books and holiday calendars |
| ⚖️ | [**Design decisions**](docs/design-decisions.md) | Why it is built this way, and where it stops |

---

## 🗂️ Project layout

```
.
├── README.md                  # this file
├── SUBMISSION.md              # technical write-up (challenge template, ≤ 800 words)
├── Makefile                   # make run / demo / up / down / test / verify / bench / clean
├── Dockerfile                 # engine + CLI + API image (python:3.12.16-slim, non-root)
├── docker-compose.yml         # api + web (+ one-shot demo), healthchecks, read-only containers
├── .dockerignore / .gitattributes   # build context; LF endings for Makefile, Dockerfiles, YAML
├── docs/
│   ├── README.md + *.md       # the documentation pages linked above
│   ├── assets/logo.svg        # brand mark (also the dashboard's favicon)
│   └── screenshots/           # dashboard screenshots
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
├── tests/               # 1,225 Python tests (see [Invariants & tests](docs/invariants-and-testing.md))
└── web/                 # Next.js dashboard (see [Dashboard](docs/dashboard.md))
    ├── Dockerfile       # deps → lint/test/build → minimal standalone runtime (node:24.23.0-alpine)
    ├── next.config.ts   # API rewrites, standalone output, proxy timeout
    ├── package.json     # exact-pinned dependencies (+ package-lock.json)
    └── src/
        ├── app/         # one folder per page: page.tsx (metadata) + view.tsx (client UI)
        ├── components/  # ui.tsx (primitives), charts.tsx (chart chrome), shell.tsx (rail, ticker,
        │                #   command palette, page header), nav.ts, motion.tsx, schedule chart
        └── lib/         # api.ts (fetch + hooks), types.ts (API contract), format.ts, tests
```

---

## 📝 Technical write-up

[**SUBMISSION.md**](SUBMISSION.md) is the challenge write-up (≤ 800 words): problem definition, approach,
UI, architecture, invariants, benchmarks, scaling limits at 10×, and the AI assistance audit log.
