# SEC-036 synthetic index benchmark

Run `python -B sec036_benchmark.py --pages 500` to measure the synthetic
obligation index. Sizes 10, 50, 100, 500, 1000 and 2000 are supported.
The benchmark writes only to a temporary directory and reports the fixture digest,
environment, timings, query plan, database size and exact count comparison.

The benchmark maps each surrogate to page, element, perspective and pass. It measures
batch ingest, checkpoint validation, indexed single-page updates, and full aggregate
rebuild separately. The transactional count is compared with a full scan and the
deterministic status oracle. The database is synthetic and disposable.

Use `--samples 3` for independent runs and raw samples with wall/CPU times and
nearest-rank percentiles. Failed runs remain in the report and cause a nonzero exit.
RSS is the process lifetime high-water mark when available, otherwise null.
Cache state is uncontrolled. Small sample percentiles have limited statistical value.
The benchmark does not measure PDF parsing, browser latency, AI execution or the full
application. No performance budget is certified.
