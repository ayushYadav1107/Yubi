<div align="center">

<a href="../README.md"><img src="assets/logo.svg" width="28" alt="Parity" align="center" /></a>&nbsp; [**Parity**](../README.md) · [Getting started](getting-started.md) · [Overview](overview.md) · [Architecture](architecture.md) · [Conventions & math](conventions-and-math.md) · [Invariants & tests](invariants-and-testing.md) · **Performance** · [CLI](cli.md) · [HTTP API](api.md) · [Dashboard](dashboard.md) · [Data formats](data-formats.md) · [Design decisions](design-decisions.md)

</div>

---

# ⚡ Performance

> Throughput, latency, Docker vs native, profiling wins, HTTP numbers.

Measured with `bench --n 100000` (100,000 instruments drawn from 20,000 unique synthetic
bonds, 1.74M cash flows, single process) on one Intel Core 13th-gen laptop. The two
columns are the Docker image (`make bench`) and native Windows 11:

| Phase | Docker (Linux, Python 3.12.16) | Native Windows (Python 3.11.9) |
|---|---|---|
| Price from yield (numeric kernel) | **~2,250,000 instruments/s** | ~547,000 instruments/s |
| Yield from price (numeric kernel, ≤ 12 Newton iterations) | **~367,000 instruments/s** | ~72,500 instruments/s |
| Book build, warm caches | 0.28 s per 100k | 0.86 s per 100k |
| Book build, cold (20k new schedules, one-off reference-data cost) | 5.9 s | 31.8 s |
| Single-instrument request latency (in process) | p50 0.17 ms, p99 0.38 ms | p50 1.27 ms, p99 3.3 ms |
| Round-trip yield error (max) | 1.2e-11 | 1.2e-11 |

Both use NumPy 2.4.6 and produce the same numbers. The Linux build is 4–5× faster on the
same hardware, which is why the Docker figures are the headline numbers.

Profiling-driven optimisations (before → after): cached `Bond` hash, memoised coupon grid,
schedule-as-arrays slicing, `exp/log1p` kernel with derivative factors hoisted out of the
per-flow sums, active-set compaction in the solver, approximate-yield first guess —
yield solving went from 22.8k/s to 72.5k/s and warm book build from 4.6 s to 0.86 s.

**Over HTTP** (`uvicorn`, 1 worker, same laptop, gzip on). One `POST /api/v1/price` with
20,000 quotes plus 2,000 ad-hoc term sheets:

| Measurement | Result |
|---|---|
| Warm request, end to end (parse → price → typed response, 7 MB JSON) | ~0.7 s |
| ... of which pricing in the service layer | ~0.25 s |
| First request (cold schedules for 2,000 new bonds) | ~1.4 s |
| Single-quote round trip | p50 1.7 ms, p99 2.6 ms |

Turning NumPy results into JSON one cell at a time used to cost 1.7 s per 20k rows, more than
the pricing itself. `service._col` now converts a whole column at a time (`ndarray.tolist()`,
then NaN → `null`), which brought it down to ~0.1 s.

---

<table width="100%"><tr>
<td align="left" width="33%">

[← ✅ Invariants & tests](invariants-and-testing.md)

</td>
<td align="center" width="34%">

[🏠 Home](../README.md) · [📚 All docs](README.md)

</td>
<td align="right" width="33%">

[⌨️ CLI →](cli.md)

</td>
</tr></table>
