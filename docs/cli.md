<div align="center">

<a href="../README.md"><img src="assets/logo.svg" width="28" alt="Parity" align="center" /></a>&nbsp; [**Parity**](../README.md) · [Getting started](getting-started.md) · [Overview](overview.md) · [Architecture](architecture.md) · [Conventions & math](conventions-and-math.md) · [Invariants & tests](invariants-and-testing.md) · [Performance](performance.md) · **CLI** · [HTTP API](api.md) · [Dashboard](dashboard.md) · [Data formats](data-formats.md) · [Design decisions](design-decisions.md)

</div>

---

# ⌨️ CLI reference

> Every command: price, analytics, schedule, bookbuild, elasticity, verify, bench, serve.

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

<table width="100%"><tr>
<td align="left" width="33%">

[← ⚡ Performance](performance.md)

</td>
<td align="center" width="34%">

[🏠 Home](../README.md) · [📚 All docs](README.md)

</td>
<td align="right" width="33%">

[🌐 HTTP API →](api.md)

</td>
</tr></table>
