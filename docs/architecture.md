<div align="center">

<a href="../README.md"><img src="assets/logo.svg" width="28" alt="Parity" align="center" /></a>&nbsp; [**Parity**](../README.md) · [Getting started](getting-started.md) · [Overview](overview.md) · **Architecture** · [Conventions & math](conventions-and-math.md) · [Invariants & tests](invariants-and-testing.md) · [Performance](performance.md) · [CLI](cli.md) · [HTTP API](api.md) · [Dashboard](dashboard.md) · [Data formats](data-formats.md) · [Design decisions](design-decisions.md)

</div>

---

# 🏗️ Architecture & execution flow

> Layers, the pricing pipeline, and one request end to end.

```mermaid
%%{init: {"theme": "base", "themeVariables": {"fontFamily": "Inter, Segoe UI, sans-serif", "fontSize": "14px", "lineColor": "#8b8fa8", "edgeLabelBackground": "#eef2ff", "clusterBkg": "#f8f7ff", "clusterBorder": "#c7c9f9"}}}%%
flowchart LR
    subgraph IN["📥 Inputs (data, not code)"]
        direction TB
        TS["📄 Term sheets<br/><small>JSON</small>"]
        Q["💹 Quotes<br/><small>CSV</small>"]
        C["📈 Par / zero curve<br/><small>JSON</small>"]
        B["🧾 Bid book<br/><small>CSV</small>"]
        H["📅 Holiday calendars<br/><small>CSV</small>"]
    end

    subgraph DOM["🧩 Domain layer · pure functions, memoised"]
        direction TB
        DC["daycount.py<br/><small>7 conventions incl. SEBI</small>"]
        CAL["calendar.py<br/><small>rolls · T+n</small>"]
        T["termsheet.py<br/><small>Bond + market presets</small>"]
        S["schedule.py<br/><small>periods · accrued · settlement</small>"]
    end

    subgraph CMP["⚙️ Compute layer"]
        direction TB
        E["engine.py<br/><small>flat Book → NumPy kernels<br/>vectorised Newton</small>"]
        R["reference.py<br/><small>50-digit Decimal oracle</small>"]
        CV["curve.py<br/><small>bootstrap · interpolation</small>"]
        SP["spreads.py<br/><small>Z/G-spread · KRD · scenarios</small>"]
        D["demand.py<br/><small>book build · elasticity</small>"]
    end

    SV{{"🔌 service.py<br/><small>JSON-safe use cases</small>"}}

    subgraph OUT["🖥️ Interfaces"]
        direction TB
        CLI["⌨️ cli.py<br/><small>python -m bondengine</small>"]
        API["🌐 api.py<br/><small>FastAPI /api/v1 + OpenAPI</small>"]
        WEB["✨ web/<br/><small>Next.js dashboard</small>"]
    end

    TS --> T
    H --> CAL
    DC & CAL & T --> S
    S --> E & R
    C --> CV --> SP
    E --> SP & D
    B --> D
    Q --> SV
    E & SP & D --> SV
    SV --> CLI & API
    API ==>|"JSON over same-origin proxy"| WEB
    R -.->|"parity tests · verify"| E

    classDef input fill:#e0f2fe,stroke:#0284c7,color:#0c4a6e,stroke-width:1.5px
    classDef domain fill:#ede9fe,stroke:#7c3aed,color:#3b0764,stroke-width:1.5px
    classDef compute fill:#4f46e5,stroke:#312e81,color:#ffffff,stroke-width:1.5px
    classDef oracle fill:#a855f7,stroke:#6b21a8,color:#ffffff,stroke-width:1.5px
    classDef service fill:#f59e0b,stroke:#b45309,color:#1c1917,stroke-width:2px
    classDef iface fill:#06b6d4,stroke:#0e7490,color:#ffffff,stroke-width:1.5px
    class TS,Q,C,B,H input
    class DC,CAL,T,S domain
    class E,CV,SP,D compute
    class R oracle
    class SV service
    class CLI,API,WEB iface
```

**Layering rules.** Arrows only point right: the domain layer knows nothing about NumPy,
the compute layer knows nothing about HTTP, and the CLI, API and dashboard are thin
adapters over `service.py`. That is why the same numbers come out of every interface.

## Execution flow of a pricing request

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

The same steps as a pipeline, with what is cached at each stage:

```mermaid
%%{init: {"theme": "base", "themeVariables": {"fontFamily": "Inter, Segoe UI, sans-serif", "lineColor": "#8b8fa8", "edgeLabelBackground": "#eef2ff"}}}%%
flowchart LR
    A["📄 Term sheet"] -->|"from_dict<br/>validate"| B["🧱 Bond<br/><small>frozen · hash cached</small>"]
    B -->|"build_schedule<br/><b>lru_cache</b>"| C["📅 Schedule<br/><small>periods · coupons · principal</small>"]
    C -->|"schedule_arrays<br/><b>cached</b>"| D["🔢 Flow arrays<br/><small>per bond</small>"]
    D -->|"instrument_flows<br/>slice at settlement"| E["✂️ Remaining flows<br/><small>t · amount · τ</small>"]
    E -->|"build_book<br/>concatenate"| F["📚 Book<br/><small>flat arrays + owner</small>"]
    F -->|"exp · log1p<br/>bincount"| G["⚡ Kernel<br/><small>price · risk · yield</small>"]
    G -->|"column-wise<br/>NaN → null"| H["✅ Rows<br/><small>JSON-safe</small>"]

    classDef a fill:#e0f2fe,stroke:#0284c7,color:#0c4a6e
    classDef b fill:#ede9fe,stroke:#7c3aed,color:#3b0764
    classDef c fill:#4f46e5,stroke:#312e81,color:#fff
    classDef d fill:#10b981,stroke:#047857,color:#fff
    class A a
    class B,C,D b
    class E,F,G c
    class H d
```

And one HTTP request from the dashboard, end to end:

```mermaid
%%{init: {"theme": "base", "themeVariables": {"fontFamily": "Inter, Segoe UI, sans-serif", "actorBkg": "#4f46e5", "actorTextColor": "#ffffff", "actorBorder": "#312e81", "actorLineColor": "#a5b4fc", "signalColor": "#6366f1", "signalTextColor": "#6366f1", "loopTextColor": "#6366f1", "labelBoxBkgColor": "#4f46e5", "labelBoxBorderColor": "#312e81", "labelTextColor": "#ffffff", "noteBkgColor": "#fef3c7", "noteBorderColor": "#f59e0b", "activationBkgColor": "#e0e7ff", "activationBorderColor": "#6366f1", "sequenceNumberColor": "#ffffff"}}}%%
sequenceDiagram
    autonumber
    actor U as Analyst
    participant W as Dashboard<br/>(Next.js)
    participant A as API<br/>(FastAPI)
    participant S as service.py
    participant E as engine.py<br/>(NumPy)

    U->>W: type a clean price
    Note over W: debounced 250 ms,<br/>older request aborted
    W->>+A: POST /api/v1/price (same-origin rewrite)
    A->>A: Pydantic: types, ranges,<br/>no unknown fields, no NaN/∞
    alt request invalid
        A-->>W: 422 + message (input not echoed)
    else valid
        A->>+S: price_quotes(bonds, quotes)
        S->>+E: build_book → solve yields
        Note over E: schedules & flow arrays<br/>come from cache when warm
        E-->>-S: arrays (NaN + error for bad rows)
        S-->>-A: JSON-safe rows
        A-->>-W: 200 + Server-Timing, X-Request-ID
    end
    W-->>U: yield, YTW, risk, charts
```

**Determinism.** `np.bincount` accumulates each instrument's flows sequentially in schedule
order, so an instrument's numbers depend only on its own flows. Results are **bit-identical**
whether a bond is priced alone, inside a 100k batch, or with the batch shuffled — enforced by tests.

---

<table width="100%"><tr>
<td align="left" width="33%">

[← 🧭 Overview](overview.md)

</td>
<td align="center" width="34%">

[🏠 Home](../README.md) · [📚 All docs](README.md)

</td>
<td align="right" width="33%">

[📐 Conventions & math →](conventions-and-math.md)

</td>
</tr></table>
