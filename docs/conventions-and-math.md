<div align="center">

<a href="../README.md"><img src="assets/logo.svg" width="28" alt="Parity" align="center" /></a>&nbsp; [**Parity**](../README.md) · [Getting started](getting-started.md) · [Overview](overview.md) · [Architecture](architecture.md) · **Conventions & math** · [Invariants & tests](invariants-and-testing.md) · [Performance](performance.md) · [CLI](cli.md) · [HTTP API](api.md) · [Dashboard](dashboard.md) · [Data formats](data-formats.md) · [Design decisions](design-decisions.md)

</div>

---

# 📐 Market conventions & mathematics

> Day counts, calendars, SEBI rules, presets; price, risk, yield solver, curves, demand.

## Market conventions supported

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

## Mathematical formulation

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

```mermaid
%%{init: {"theme": "base", "themeVariables": {"fontFamily": "Inter, Segoe UI, sans-serif", "lineColor": "#8b8fa8", "edgeLabelBackground": "#eef2ff"}}}%%
flowchart TD
    S(["🎯 All quotes: target dirty price P"]) --> G["First guess y₀ = (C + (F−P)/n) / ((F+P)/2)<br/>bracket [lo, hi]"]
    G --> K["⚡ One vectorised pass over the <b>active</b> rows<br/>PV(y), dPV/dy via exp · log1p · bincount"]
    K --> C{"|PV − P| ≤ tol ?"}
    C -->|yes| D["✅ Row converged<br/>leaves the active set"]
    C -->|no| N["Newton step y − (PV−P)/PV′<br/>shrink bracket"]
    N --> I{"step inside<br/>[lo, hi] ?"}
    I -->|yes| K
    I -->|no| B["Bisect: y = (lo+hi)/2"] --> K
    D --> E(["📦 Yields for every row<br/>≤ 12 iterations · NaN + error if no bracket"])

    classDef start fill:#4f46e5,stroke:#312e81,color:#fff
    classDef step fill:#ede9fe,stroke:#7c3aed,color:#3b0764
    classDef hot fill:#f59e0b,stroke:#b45309,color:#1c1917
    classDef ok fill:#10b981,stroke:#047857,color:#fff
    classDef q fill:#e0f2fe,stroke:#0284c7,color:#0c4a6e
    class S,E start
    class G,N,B step
    class K hot
    class D ok
    class C,I q
```

**Curves & spreads.** A par curve is bootstrapped on the coupon grid: par yields are
interpolated onto `t_k = k/f` (monotone cubic, so a change of slope at a pillar never becomes a
step in the forwards) and `DF_k = (1 − c_k/f · Σ_{j<k} DF_j) / (1 + c_k/f)`, which makes every
grid par bond price exactly 100. Zero rates are continuously compounded on ACT/365F time `τ`;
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

```mermaid
%%{init: {"theme": "base", "themeVariables": {"fontFamily": "Inter, Segoe UI, sans-serif", "lineColor": "#8b8fa8", "edgeLabelBackground": "#eef2ff"}}}%%
flowchart LR
    BB["🧾 Bid book<br/><small>bidder · yield · amount · time</small>"] --> AL["🏛️ Book building<br/><small>yield-time or pro-rata<br/>lots · green shoe · max yield</small>"]
    AL --> CO(["Cut-off yield<br/>+ allotments"])
    BB --> DS["📊 Demand schedule<br/><small>cumulative amount by price</small>"]
    DS --> OLS["📐 ln Q = a + ε ln P<br/><small>OLS · HC1 robust errors</small>"]
    OLS --> MC["🎲 Sample (a, ε) from<br/>their covariance"]
    MC --> CY["⚡ Batch-solve P* = (S/A)^(1/ε)<br/>→ yields"]
    CY --> OUT(["Clearing yield for size S<br/>+ 95% band"])

    classDef data fill:#e0f2fe,stroke:#0284c7,color:#0c4a6e
    classDef step fill:#ede9fe,stroke:#7c3aed,color:#3b0764
    classDef hot fill:#4f46e5,stroke:#312e81,color:#fff
    classDef out fill:#10b981,stroke:#047857,color:#fff
    class BB data
    class AL,DS,OLS,MC step
    class CY hot
    class CO,OUT out
```

---

<table width="100%"><tr>
<td align="left" width="33%">

[← 🏗️ Architecture](architecture.md)

</td>
<td align="center" width="34%">

[🏠 Home](../README.md) · [📚 All docs](README.md)

</td>
<td align="right" width="33%">

[✅ Invariants & tests →](invariants-and-testing.md)

</td>
</tr></table>
