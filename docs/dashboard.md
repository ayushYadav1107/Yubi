<div align="center">

<a href="../README.md"><img src="assets/logo.svg" width="28" alt="Parity" align="center" /></a>&nbsp; [**Parity**](../README.md) · [Getting started](getting-started.md) · [Overview](overview.md) · [Architecture](architecture.md) · [Conventions & math](conventions-and-math.md) · [Invariants & tests](invariants-and-testing.md) · [Performance](performance.md) · [CLI](cli.md) · [HTTP API](api.md) · **Dashboard** · [Data formats](data-formats.md) · [Design decisions](design-decisions.md)

</div>

---

# ✨ Dashboard

> Screenshots, the eight pages, how it talks to the API, design rules.

`web/` is a Next.js 16 (App Router) app in TypeScript, using React 19, Tailwind CSS 4,
shadcn/ui-style components (cva + tailwind-merge) and Recharts. Every number it shows is
computed live by the API. The app only formats and charts results; it does no pricing.

<table>
  <tr>
    <td width="50%"><img src="screenshots/overview-dark.png" alt="Overview, dark theme" /></td>
    <td width="50%"><img src="screenshots/pricer-light.png" alt="Pricer, light theme" /></td>
  </tr>
  <tr>
    <td align="center"><sub><b>Overview</b> · live hero KPIs, curve and spreads (dark)</sub></td>
    <td align="center"><sub><b>Pricer</b> · price ⇄ yield as you type (light)</sub></td>
  </tr>
  <tr>
    <td width="50%"><img src="screenshots/primary-light.png" alt="Primary market, light theme" /></td>
    <td width="50%"><img src="screenshots/curve-dark.png" alt="Yield curve builder, dark theme" /></td>
  </tr>
  <tr>
    <td align="center"><sub><b>Primary market</b> · book building and elasticity (light)</sub></td>
    <td align="center"><sub><b>Yield curve</b> · edit pillars, compare forwards (dark)</sub></td>
  </tr>
</table>

| Page | What it shows |
|---|---|
| **Overview** | Hero banner with live KPIs (count-up), the zero curve drawn across it, the reference curve (par, zero, 3M forward), Z-spread by bond, the sample book priced with yield-to-worst |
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

```mermaid
%%{init: {"theme": "base", "themeVariables": {"fontFamily": "Inter, Segoe UI, sans-serif", "lineColor": "#8b8fa8", "edgeLabelBackground": "#eef2ff", "clusterBkg": "#f8f7ff", "clusterBorder": "#c7c9f9"}}}%%
flowchart LR
    subgraph BROWSER["🧑‍💻 Browser"]
        direction TB
        SH["Shell<br/><small>rail nav · ticker · Ctrl K palette · theme</small>"]
        PG["8 pages<br/><small>page.tsx (metadata) + view.tsx (client)</small>"]
        HK["lib/api.ts hooks<br/><small>useGet · usePost · debounce · abort</small>"]
        SH --- PG --> HK
    end
    subgraph NEXT["▲ Next.js server (standalone)"]
        RW["rewrites<br/><small>/api/v1/* · /api/ready · /docs</small>"]
    end
    subgraph PY["🐍 FastAPI"]
        AP["/api/v1<br/><small>typed models · OpenAPI</small>"]
    end
    HK -->|"same origin, no CORS"| RW -->|"BONDENGINE_API_URL"| AP

    classDef b fill:#ede9fe,stroke:#7c3aed,color:#3b0764
    classDef n fill:#111827,stroke:#4b5563,color:#fff
    classDef p fill:#4f46e5,stroke:#312e81,color:#fff
    class SH,PG,HK b
    class RW n
    class AP p
```

**Design.**
* **Look.** An "aurora" theme: soft colour fields behind glass cards, a dark navigation rail in
  both themes, a brand gradient (indigo → violet → cyan) reserved for chrome, and entrance
  animations that switch off under `prefers-reduced-motion`.
* **Speed of use.** A command palette (**Ctrl/⌘ K**) jumps to any page or action, and a ticker
  in the header scrolls the sample book as priced by the engine.
* **Colours** for data are the validated data-viz palette, with separate light and dark steps that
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

<table width="100%"><tr>
<td align="left" width="33%">

[← 🌐 HTTP API](api.md)

</td>
<td align="center" width="34%">

[🏠 Home](../README.md) · [📚 All docs](README.md)

</td>
<td align="right" width="33%">

[🗃️ Data formats →](data-formats.md)

</td>
</tr></table>
