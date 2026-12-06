<div align="center">

<a href="../README.md"><img src="assets/logo.svg" width="28" alt="Parity" align="center" /></a>&nbsp; [**Parity**](../README.md) · [Getting started](getting-started.md) · [Overview](overview.md) · [Architecture](architecture.md) · [Conventions & math](conventions-and-math.md) · [Invariants & tests](invariants-and-testing.md) · [Performance](performance.md) · [CLI](cli.md) · [HTTP API](api.md) · [Dashboard](dashboard.md) · **Data formats** · [Design decisions](design-decisions.md)

</div>

---

# 🗃️ Data formats

> Term sheets, quotes, curves, bid books and holiday calendars.

## Term sheet (JSON array of objects)

| Field | Type | Default | Notes |
|---|---|---|---|
| `bond_id` | string | required | unique |
| `market` | `GENERIC` \| `IN_GSEC` \| `IN_CORP` \| `US_TSY` \| `EUROBOND` | `GENERIC` | preset applied first |
| `issue_date`, `maturity_date` | ISO date | required | |
| `coupon_rate` | decimal | required | `0.0718` = 7.18% |
| `frequency` | 0, 1, 2, 4, 12 | 2 | 0 = zero coupon |
| `day_count` | see [conventions](conventions-and-math.md) | `30/360` | |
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

## Quotes (CSV)
`bond_id,settlement,clean_price,yield` — exactly one of `clean_price` / `yield` per row (yield as decimal).

## Curve (JSON)
```json
{"name": "IN-GSEC-PAR", "as_of": "2026-07-07", "type": "par", "frequency": 2,
 "interpolation": "MONOTONE_CUBIC",
 "points": [{"tenor": "3M", "rate": 0.056}, {"tenor": "10Y", "rate": 0.064}]}
```
`type` is `par` (bootstrapped) or `zero` (continuously compounded zeros). Tenors: `30D`, `2W`, `6M`, `10Y` or years.

## Bid book (CSV)
`bidder,yield,amount,time` — yield as decimal, amount in currency units (e.g. INR crore), `time` = arrival order.

## Holiday calendar (CSV)
`date,name` — one row per holiday. Replace `data/holidays/IN.csv` (sample fixed-date holidays only)
with the exchange's published list; no code change is needed.

---

<table width="100%"><tr>
<td align="left" width="33%">

[← ✨ Dashboard](dashboard.md)

</td>
<td align="center" width="34%">

[🏠 Home](../README.md) · [📚 All docs](README.md)

</td>
<td align="right" width="33%">

[⚖️ Design decisions →](design-decisions.md)

</td>
</tr></table>
