<div align="center">

<a href="../README.md"><img src="assets/logo.svg" width="28" alt="Parity" align="center" /></a>&nbsp; [**Parity**](../README.md) · [Getting started](getting-started.md) · [Overview](overview.md) · [Architecture](architecture.md) · [Conventions & math](conventions-and-math.md) · **Invariants & tests** · [Performance](performance.md) · [CLI](cli.md) · [HTTP API](api.md) · [Dashboard](dashboard.md) · [Data formats](data-formats.md) · [Design decisions](design-decisions.md)

</div>

---

# ✅ Invariants & testing

> What is guaranteed, how the oracle proves it, and the 1,225-test suite.

## Invariants & how they are proven

The fast engine is never trusted on its own: an independent implementation in exact
arithmetic prices the same bonds, and the two must agree.

```mermaid
%%{init: {"theme": "base", "themeVariables": {"fontFamily": "Inter, Segoe UI, sans-serif", "lineColor": "#8b8fa8", "edgeLabelBackground": "#eef2ff"}}}%%
flowchart LR
    GEN["🎲 Seeded generator<br/><small>random bonds across every<br/>convention, stub, call, amortisation</small>"] --> ENG & ORA
    ENG["⚡ engine.py<br/><small>float64 · NumPy · batch</small>"] --> CMP
    ORA["🧮 reference.py<br/><small>Fraction times · Decimal(50)<br/>Newton to 1e-30</small>"] --> CMP
    CMP{"🔍 Compare<br/>price · yield · risk"} -->|"within 1e-12 / 1e-11"| PASS(["✅ PASS<br/>tests · verify · make run"])
    CMP -->|"outside"| FAIL(["⛔ FAIL<br/>build / demo stops"])
    INV["📏 Invariants<br/><small>monotone · convex · round trips<br/>Σ KRD = eff. duration · no over-allotment</small>"] --> PASS

    classDef gen fill:#e0f2fe,stroke:#0284c7,color:#0c4a6e
    classDef eng fill:#4f46e5,stroke:#312e81,color:#fff
    classDef ora fill:#a855f7,stroke:#6b21a8,color:#fff
    classDef cmp fill:#f59e0b,stroke:#b45309,color:#1c1917
    classDef ok fill:#10b981,stroke:#047857,color:#fff
    classDef bad fill:#f43f5e,stroke:#9f1239,color:#fff
    class GEN,INV gen
    class ENG eng
    class ORA ora
    class CMP cmp
    class PASS ok
    class FAIL bad
```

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
| Bootstrapped curve reprices every par bond to 100; monotone cubic never overshoots; 3M forwards have no steps at pillars | `tests/test_curve.py` |
| Curve editor round trip: posting the quoted source points back rebuilds the identical curve | `tests/test_api.py` |
| Book building: allotted = min(size, eligible demand); no over-allotment; whole lots; strict price priority; order-independent (300 random books × 2 rules) | `tests/test_demand.py` |
| 95% elasticity CI has nominal coverage (Monte Carlo, 600 replications) | `tests/test_demand.py` |

---

## Testing

```bash
python -m pytest -q                 # everything (~10–50 s depending on machine)
python -m pytest -q tests/test_engine.py -k parity
```

```mermaid
%%{init: {"theme": "base", "themeVariables": {"fontFamily": "Inter, Segoe UI, sans-serif", "pie1": "#4f46e5", "pie2": "#a855f7", "pie3": "#06b6d4", "pie4": "#10b981", "pie5": "#f59e0b", "pie6": "#f43f5e", "pie7": "#64748b", "pieStrokeColor": "#ffffff", "pieOuterStrokeColor": "#c7c9f9", "pieSectionTextColor": "#ffffff", "pieTitleTextSize": "16px", "pieTitleTextColor": "#6366f1", "pieLegendTextColor": "#6366f1"}}}%%
pie showData title 1,225 Python tests by area
    "Schedules & accrual" : 576
    "Reference oracle" : 458
    "Curves & spreads" : 50
    "Day counts, calendars, term sheets" : 49
    "Demand & book building" : 30
    "HTTP API" : 29
    "Engine, CLI & samples" : 33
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
| `test_curve.py` | 34 | interpolation properties, bootstrap repricing, smooth forwards, validation |
| `test_spreads.py` | 16 | Z-spread closed form, KRD additivity, scenarios, quote basis |
| `test_demand.py` | 30 | allotment invariants, CI coverage, clearing identities |
| `test_cli_service.py` | 13 | every CLI command end-to-end, strict-JSON outputs |
| `test_api.py` | 29 | API = service bit for bit; curve source round trip; Z-spread moves exactly −100bp when zeros rise 100bp; validation; 404/413/422 mapping; CORS, gzip, request-ID headers; contract matches the `Bond` model |
| `web/src/lib/lib.test.ts` (Vitest) | 15 | quote CSV parsing, API error messages, axis bounds, formatting, CSV export |

All random data comes from seeded generators, so every run is reproducible. The dashboard
is also checked by `npm run lint`, `npm run typecheck` and `npm run build`.

---

<table width="100%"><tr>
<td align="left" width="33%">

[← 📐 Conventions & math](conventions-and-math.md)

</td>
<td align="center" width="34%">

[🏠 Home](../README.md) · [📚 All docs](README.md)

</td>
<td align="right" width="33%">

[⚡ Performance →](performance.md)

</td>
</tr></table>
