# UVM environment project manifests (#390–394)

An optional project-local analysis/uvm-run-manifests.json contains a
"manifests" array. Select its runId in the runtime tab. The Core rejects
snapshot/profile mismatches and non-execution manifests. The manifest is
candidate input, and its presence does not authenticate simulation results.
No connection is inferred from an EvidenceRun result.

Existing static indexing and role/checkpoint analysis are reused. The runtime
manifest supplies observed component and connection information only for the
selected run.

Targeted checks
- python -B -m unittest discover -s tests/unit -p test_uvm_project_manifest.py
- python -B -m unittest discover -s tests/acceptance -p test_uvm_environment_acceptance.py

The project manifest test and 23 acceptance tests passed. Real simulator
execution and independent evidence review remain pending.
