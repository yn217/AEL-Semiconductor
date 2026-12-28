# SVA source and attempt integration (#411–415)

The SVA adapter supplies Core timing analysis with its parsed rows. The
workbench renders that analysis and keeps expected timing separate from
observed attempts.

An optional project-local analysis/sva-attempts.json contains snapshotId,
profileId, instances and checkpoints. Each instance entry names artifactId,
span, instance and summary. Checkpoints explicitly reference instance IDs.
The Core checks evidence scope and reports remaining obligations. Candidate
files do not authenticate tool output or approve aggregation rules.

Targeted checks
- test_sva_adapter.py (5 passed)
- test_sva_project_view.py (1 passed)
- test_sva_assertion_acceptance.py (22 passed)
- node --test tests/sva-assertion.test.mjs (8 passed)

No simulator run was performed.
