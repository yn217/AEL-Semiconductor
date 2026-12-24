# Sparse index read measurement

On Windows 10 (build 19045), Python 3.10.9 and SQLite 3.39.4, the
synthetic 4,096-file warm-cache test ran 30 alternating trials. Both
implementations returned identical rows on every trial.

| Retrieval | p50 | p95 | max |
| --- | ---: | ---: | ---: |
| Per-file SQL | 1439 ms | 1590 ms | 1621 ms |
| Batched SQL | 154 ms | 201 ms | 216 ms |

Reproduce with `python tests/offset_batches_scale.py --files 4096 --samples 30`.
This measures SQLite row retrieval only. File stat, hashing, source parsing,
HTTP and browser rendering are outside the measurement. The database is
synthetic and the operating system cache was not cleared.

## Wide ASCII lines

`python -B tests/source_ascii_index_scale.py` compares indexing against commit
`71db5fe` on a synthetic 32 MiB ASCII line followed by Unicode and CRLF.
Five alternating samples on the development machine gave median 805.81 ms
for the baseline and 611.71 ms for the current implementation. Digests,
line counts and packed indexes matched. OS cache was not cleared. This
measurement covers index construction only.
