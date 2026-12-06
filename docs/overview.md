<div align="center">

<a href="../README.md"><img src="assets/logo.svg" width="28" alt="Parity" align="center" /></a>&nbsp; [**Parity**](../README.md) · [Getting started](getting-started.md) · **Overview** · [Architecture](architecture.md) · [Conventions & math](conventions-and-math.md) · [Invariants & tests](invariants-and-testing.md) · [Performance](performance.md) · [CLI](cli.md) · [HTTP API](api.md) · [Dashboard](dashboard.md) · [Data formats](data-formats.md) · [Design decisions](design-decisions.md)

</div>

---

# 🧭 What Parity does

> Capabilities at a glance: term sheets, schedules, pricing, risk, curves, demand.

| Capability | Details |
|---|---|
| **Term sheets** | Fixed-rate, zero-coupon, amortising (staggered redemption), callable, premium redemption; validated, immutable `Bond` objects with market presets (`IN_GSEC`, `IN_CORP`, `US_TSY`, `EUROBOND`). |
| **Schedules** | Coupon dates from an anchor grid, short/long first & last stubs, explicit first/penultimate dates, end-of-month rule, holiday rolls, SEBI coupon/redemption-on-holiday rules, record dates (ex-coupon). |
| **Pricing** | Clean/dirty price and accrued interest; yield from price (safeguarded vectorised Newton); yield-to-worst across all call dates; STREET and SEBI-XIRR yield conventions; quote basis per original or per outstanding face. |
| **Risk** | Macaulay & modified duration, convexity, DV01; curve-based effective duration/convexity, key-rate durations, PV01; scenario P&L (parallel, steepeners, flatteners, twist); price–yield profiles. |
| **Curves** | Par-curve bootstrapping; three interpolators (linear zero, log-linear DF, monotone cubic); Z-spread and G-spread solvers. |
| **Demand** | Electronic-book **book building** (yield-time priority or pro-rata, lots, green shoe, max yield); **price elasticity of demand** by log-log OLS with HC1 robust errors; **clearing yield** for an issue size with uncertainty bands. |
| **Verification** | Independent `Decimal`/`Fraction` oracle; parity, determinism and invariant tests; `bondengine verify` re-proves parity on demand. |

```mermaid
%%{init: {"theme": "base", "themeVariables": {"fontFamily": "Inter, Segoe UI, sans-serif", "primaryColor": "#4f46e5", "primaryTextColor": "#ffffff", "cScale0": "#4f46e5", "cScale1": "#a855f7", "cScale2": "#06b6d4", "cScale3": "#10b981", "cScale4": "#f59e0b", "cScale5": "#f43f5e", "cScaleLabel0": "#ffffff", "cScaleLabel1": "#ffffff", "cScaleLabel2": "#ffffff", "cScaleLabel3": "#ffffff", "cScaleLabel4": "#1c1917", "cScaleLabel5": "#ffffff"}}}%%
mindmap
  root((Parity))
    Term sheets
      Fixed · zero · amortising
      Calls · premium redemption
      Market presets
    Schedules
      Stubs · EOM rule
      Holiday rolls
      SEBI rules · record dates
    Pricing
      Price ⇄ yield
      Yield to worst
      STREET · SEBI XIRR
    Risk & curves
      Duration · convexity · DV01
      Bootstrap · 3 interpolators
      Z/G-spread · KRDs · scenarios
    Demand
      Book building
      Elasticity fit
      Clearing yield ± band
    Proof
      50-digit oracle
      Invariant tests
      Bit-identical batches
```

---

<table width="100%"><tr>
<td align="left" width="33%">

[← 🚀 Getting started](getting-started.md)

</td>
<td align="center" width="34%">

[🏠 Home](../README.md) · [📚 All docs](README.md)

</td>
<td align="right" width="33%">

[🏗️ Architecture →](architecture.md)

</td>
</tr></table>
