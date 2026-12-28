# Verification pattern detail (#395–400)

The existing detailed pattern checks, FIFO checkpoints and five IP oracle
adapters remain the basis of the candidate contract. The pinned oracle adapter
requires snapshot/profile, source digest and explicit required checkpoint IDs.
It rejects incomplete observations as a pass. It evaluates supplied traces
only and does not run RTL or approve gold.

The verdict viewer links current checkpoint source anchors through the common
source viewer. Mismatched version references are suppressed.

Targeted checks
- python -B -m unittest discover -s tests/unit -p test_pinned_ip_oracle.py
- node tests/workbench_verification_pattern_detail_browser.cjs

Both passed on the isolated fixture. The source-derived scenario catalog
remains draft and independent gold approval is pending.
