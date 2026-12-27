# C15 / #143 FIFO reproduction

WSL2 Linux, Python 3.11.18, Verilator 5.034. The behavioral run matched
`evidence/core/fifo-mutations.json` for the baseline and nine mutations.
The normal and fault operation logs are separate. SVA was disabled for this run.

The separate SVA run passed 32 checkpoints and recorded hits for all 14
antecedents. The raw coverage file is included and its SHA-256 matches
`fifo_sva_coverage.json`. The review packet remains unreviewed.

Reproduce with the installed Verilator, compiler and archiver:

```sh
python -B tests/run_fifo_decisions.py --make-arg CXX=g++ --make-arg LINK=g++ --make-arg AR=ar --mutations --compare evidence/core/fifo-mutations.json --report /tmp/fifo-report.json --log-dir /tmp/fifo-logs --review-packet /tmp/fifo-review.json
python -B tests/run_fifo_sim.py /tmp/fifo-sva-new --make-arg CXX=g++ --make-arg LINK=g++ --make-arg AR=ar --sva --coverage
```

The second output directory must not exist. Independent oracle review remains
pending.
