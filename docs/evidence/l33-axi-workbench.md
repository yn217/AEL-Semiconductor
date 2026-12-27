# L33 AXI Write Arbiter Workbench evidence

Issue #207, REM-037, OPC-AT-04, OPC-D07. Baseline `968a6de2`.
The runner executes the isolated RTL with bound SVA and the independent port
oracle, then imports a versioned EvidenceRun into a disposable project copy.
It registers the trace bench, response SVA and oracle source as inputs.
The original example and its existing evidence are left untouched.

## Verification

WSL Ubuntu 20.04, Verilator 5.48.0 (build `4e853d8`), G++ 10.5.0,
Python 3.10.22. The local compiler wrapper supplies coroutine and pthread flags.
The `both`, `stall`, `wlast` and `bstall` scenarios used seed 1.

```sh
python -B tests/run_axi_write_arbiter_workbench.py --project <disposable-project-copy>
python -B -m unittest discover -s tests/unit -p test_axi_write_arbiter_workbench_export.py
python -B tests/viewer_axi_evidence_versions.py --project <disposable-project-copy>
python -B tests/viewer_axi_evidence_versions.py
python -B tests/viewer_axi_write_arbiter_trace.py
```

The import returned `current` with a verified command digest. The six
checkpoints VP-AWA-01/02/04/05/06/07 reported PASS. Edge headless on Windows
showed the imported results and their requirement, RTL, SVA and pattern links.
The isolated browser controls also distinguished stale, other-profile, DEMO
and current failed results. The two focused exporter unit tests passed.

The raw trace and command record remain in the disposable project's
`verif/` directory with their registered hashes. They are not committed.
The run covers the evaluation subset, and independent review, full AXI
compliance and native Windows RTL simulation remain unaccepted.
