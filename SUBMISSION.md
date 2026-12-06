# Problem 1 – High-Precision Bond Pricing Engine (Parity)

**Candidate Name:** Ayush Yadav
**Institution & Roll Identifier:** VIT Bhopal | 23BAI10006
**GitHub Repository Link:** https://github.com/ayushYadav1107/parity_bond_engine
**Target Commit Hash:** `<COMMIT SHA>`

## 1. Problem Definition

Price bonds from term sheets and quotes deterministically, at book scale, under real
conventions: day counts, holiday rolls, stubs, record dates, SEBI rules, calls, amortisation.
Then answer the issuer's question: what yield places a given size? Precision must be proven,
not assumed.

## 2. Solution Approach with Use Case

1. Load term sheets (JSON) on a market preset (`IN_GSEC`, `IN_CORP`, `US_TSY`, `EUROBOND`).
2. Price quotes (price or yield per row): clean/dirty, accrued, yield-to-worst, duration,
   convexity, DV01. A bad row gets an error; the batch never fails.
3. Against a bootstrapped curve: Z/G-spreads, key-rate durations, scenario P&L.
4. For a new issue: allot the bid book, fit price elasticity of demand, get the clearing yield
   with a 95% band.

Every step runs from the CLI, REST API or dashboard; `make run` does it all in Docker.

**Trade-offs.** Python + NumPy over C++/Rust: reviewable code, vectorised speed. A second,
50-digit `Decimal` oracle doubles the pricing code but makes precision a tested property.

## 3. User Interface Design

Parity's Next.js 16 / React 19 dashboard has eight pages: overview, pricer, batch, risk, curve builder,
term sheets, primary market, performance. Light/dark themes, colour-blind-checked palette, a
table view behind every chart, Swagger docs for the API.

## 4. System Architecture & Technical Approach

Pure, cached domain modules (day count, calendar, term sheet, schedule) feed a NumPy engine and
the oracle; one service layer serves the CLI, FastAPI and the dashboard.

- **Price:** `dirty(y) = Σ CFᵢ(1 + y/m)^(−tᵢ)`, `tᵢ` in ICMA fractional periods (street) or
  actual/365 (SEBI XIRR). **Z-spread** `s`: `Σ CFᵢ·DF(τᵢ)·e^(−sτᵢ) = P`.
- **Demand:** `Q = A·P^ε` by log-log OLS with HC1 errors; clearing price `(S/A)^(1/ε)`.
- **Book layout:** all cash flows in flat arrays (`t`, `amount`, `owner`); one `exp` per flow,
  `np.bincount` per instrument, so summation order per bond is fixed.
- **Yield solver:** vectorised Newton, bisection-safeguarded inside a bracket; converged rows
  leave the active set (≤ 12 iterations).
- Schedules memoised; cash amounts quantised to 1e-10 so float noise never enters flows.

## 5. Invariants, Concurrency & Edge Conditions

Proven by 1,225 pytest and 15 Vitest tests:

- Engine = oracle on random bonds over every convention (measured: price 3e-14, yield 4e-13).
- Results bit-identical alone, in a batch, shuffled or repeated.
- Schedules: contiguous periods, business-day payments, principal conservation, no date drift.
- Σ key-rate durations = effective duration (1e-13); bootstrapped curve reprices par to 100.
- Book building: no over-allotment, whole lots, price priority, order-independent (300 books).
- Elasticity 95% interval covers 96% in 600 Monte Carlo runs.

Concurrency: stateless handlers and read-only cached arrays; workers share nothing mutable.
Edge cases: SEBI leap years, month-end drift, holiday-rolled maturities, stubs, ex-coupon,
settlement after maturity, unknown bonds, NaN/∞ input, oversized payloads.

## 6. Empirical Benchmarks & Performance Metrics

Intel Core i7 13th-gen laptop, Docker Desktop (Linux), Python 3.12.16, NumPy 2.4.6, one
process; 100k instruments from 20k seeded synthetic bonds (1.74M cash flows).

- **Throughput:** 2.25M prices/s, 367k yield solves/s.
- **Book build:** 0.28 s warm, 5.9 s cold.
- **Latency:** single request p50 0.17 ms, p99 0.38 ms; 20k quotes over HTTP ~0.7 s.
- **Out-of-sample:** 20k unseen bonds (seed 7), max yield error 1.2e-10.
- **Speedup:** profiling lifted native yield solving from 22.8k/s to 72.5k/s.
- **`make run`** with images built: 24 s.

## 7. Trade-Off Analysis & Scalability Limits

- **Memory for speed:** flow arrays (~56 MB per 100k instruments) and schedules are cached in
  every worker process.
- **float64 engine, exact oracle only for verification:** far faster than `Decimal` throughout.

**At 10× (1M instruments, 200k bonds)** the kernel stays cheap (~0.5 s prices, ~3 s yields).
Bottlenecks: cold schedule generation in Python (~60 s), JSON responses (~35 s, ~350 MB) and
per-worker caches (~0.6 GB each). Remediation: build schedule arrays once at bond onboarding
into a columnar store (Arrow/Parquet), memory-map them across workers, stream Arrow responses,
shard books by bond ID.

## 8. AI Assistance Audit Log

**Tools:** Claude Code (Anthropic, Claude Opus) for code, tests and documentation; every change
verified by tests, the oracle or the running app.

1. **Identical "random" bonds.** An AI-written property test re-seeded the RNG per bond, so
   the 400-bond sweep tested one bond. Fix: one shared RNG plus a coverage test, which then
   exposed a wrong principal-conservation assertion for amortising premium bonds.
2. **Bump-and-reprice risk.** Finite-difference key-rate durations missed effective duration
   by 2e-7 (O(h²) truncation). Replaced with analytic derivatives: exact to 1e-13.
3. **Collapsing forward.** The API sampled the 3M forward over `(t, t+3M]`; at 30Y that ran
   past the last pillar into flat extrapolation. Spotted on the dashboard; fixed to
   `(t−3M, t]` with a test.
