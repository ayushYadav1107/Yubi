<div align="center">

<a href="../README.md"><img src="assets/logo.svg" width="28" alt="Parity" align="center" /></a>&nbsp; [**Parity**](../README.md) · [Getting started](getting-started.md) · [Overview](overview.md) · [Architecture](architecture.md) · [Conventions & math](conventions-and-math.md) · [Invariants & tests](invariants-and-testing.md) · [Performance](performance.md) · [CLI](cli.md) · [HTTP API](api.md) · [Dashboard](dashboard.md) · [Data formats](data-formats.md) · **Design decisions**

</div>

---

# ⚖️ Design decisions & known limits

> Why it is built this way, and where it stops.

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
  persist them; [the write-up's scalability section](../SUBMISSION.md#7-trade-off-analysis--scalability-limits) sizes the 10× case.
* Z-spread on callable bonds is to maturity; an option-adjusted spread needs a short-rate model.
* Floating-rate notes, inflation-linked bonds and sinking funds with random draws are out of scope.
* `data/holidays/IN.csv` holds fixed-date national holidays only; load the exchange calendar for production use.
* Sample bonds, curve and bid book are **illustrative**, not market data.

---

<table width="100%"><tr>
<td align="left" width="33%">

[← 🗃️ Data formats](data-formats.md)

</td>
<td align="center" width="34%">

[🏠 Home](../README.md) · [📚 All docs](README.md)

</td>
<td align="right" width="33%">

[📝 Write-up →](../SUBMISSION.md)

</td>
</tr></table>
