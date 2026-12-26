# SEC-036 synthetic index benchmark

Run `python -B sec036_benchmark.py --pages 500` to measure the synthetic
obligation index. Sizes 10, 50, 100, 500, 1000 and 2000 are supported.
The benchmark writes only to a temporary directory and reports the fixture digest,
environment, timings, query plan, database size and exact count comparison.

The benchmark measures a generated SQLite index with a deterministic status oracle,
including batch ingest and a single-page update. It does not measure PDF parsing,
browser latency, real AI execution, peak memory or the full application. Timings are
single-sample with uncontrolled cache state. No performance budget is certified.
