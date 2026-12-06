<div align="center">

<a href="../README.md"><img src="assets/logo.svg" width="28" alt="Parity" align="center" /></a>&nbsp; [**Parity**](../README.md) · **Getting started** · [Overview](overview.md) · [Architecture](architecture.md) · [Conventions & math](conventions-and-math.md) · [Invariants & tests](invariants-and-testing.md) · [Performance](performance.md) · [CLI](cli.md) · [HTTP API](api.md) · [Dashboard](dashboard.md) · [Data formats](data-formats.md) · [Design decisions](design-decisions.md)

</div>

---

# 🚀 Getting started

> One-command Docker run, out-of-sample data, running without Docker.

## One command (Docker)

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

Without `make` (for example Windows PowerShell), one command still builds the image and runs
the whole pipeline on the sample data, oracle parity check included:

```bash
docker compose run --rm --build demo   # build + end-to-end pipeline -> ./out (~10 s when cached)
```

To also start the API and dashboard, run the same three steps `make run` runs:

```bash
docker compose build
docker compose run --rm demo           # pipeline -> ./out
docker compose up -d --wait api web    # API + dashboard, healthy
```

```mermaid
%%{init: {"theme": "base", "themeVariables": {"fontFamily": "Inter, Segoe UI, sans-serif", "lineColor": "#8b8fa8", "edgeLabelBackground": "#eef2ff", "clusterBkg": "#f8f7ff", "clusterBorder": "#c7c9f9"}}}%%
flowchart LR
    MR(["▶️ make run"]) --> BLD["🏗️ docker compose build<br/><small>API image: pip install + pip check<br/>web image: lint · test · typecheck · build</small>"]
    BLD --> DEMO["🧪 demo (one-shot)<br/><small>price · analytics · schedule · book build<br/>elasticity · oracle parity · benchmark</small>"]
    DEMO -->|"parity PASS"| UP["🚦 up --wait api web"]
    DEMO -.->|"parity FAIL → stop"| X(["⛔"])
    DEMO --> OUT[("📁 ./out<br/><small>CSV + JSON reports</small>")]

    subgraph STACK["🐳 Running stack · non-root · read-only FS · healthchecks"]
        direction LR
        WEB["✨ web :3000<br/><small>Next.js standalone</small>"] -->|"rewrites /api/v1/*"| API["🌐 api :8000<br/><small>uvicorn · 2 workers</small>"]
    end
    UP --> STACK
    USER(["🧑‍💻 Browser"]) -->|"localhost:3000"| WEB

    classDef go fill:#4f46e5,stroke:#312e81,color:#fff
    classDef step fill:#ede9fe,stroke:#7c3aed,color:#3b0764
    classDef run fill:#06b6d4,stroke:#0e7490,color:#fff
    classDef data fill:#fef3c7,stroke:#f59e0b,color:#78350f
    classDef bad fill:#f43f5e,stroke:#9f1239,color:#fff
    class MR,USER go
    class BLD,DEMO,UP step
    class WEB,API run
    class OUT data
    class X bad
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

Other targets: `make test` (all 1,225 Python tests in the image), `make verify` (oracle
parity on 500 random bonds), `make bench` (100k instruments), `make logs`, `make down`,
`make clean`, and `make help` for the full list.

## Out-of-sample and your own data (Docker)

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
For your own data, put `bonds.json` and `quotes.csv` (formats in [Data formats](data-formats.md)) under `./out/mine/` and
pass `--bonds /app/out/mine/bonds.json --quotes /app/out/mine/quotes.csv`.

## Without Docker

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

<table width="100%"><tr>
<td align="left" width="33%">

[← 🏠 README](../README.md)

</td>
<td align="center" width="34%">

[🏠 Home](../README.md) · [📚 All docs](README.md)

</td>
<td align="right" width="33%">

[🧭 Overview →](overview.md)

</td>
</tr></table>
