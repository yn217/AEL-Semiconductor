# Coverage scope safeguards (#401–410)

Code coverage summaries now keep incomplete measurements separate from final
percentages. A sum with missing measurements reports a lower bound separately;
a union can establish a hit from a known positive observation. An observed
zero with an unmeasured run remains unmeasured.

Functional coverage link approvals must explicitly match link, profile and
definition digest. Coverage hits do not establish expected-value verification.

Targeted checks
- python -B -m unittest discover -s tests/unit -p test_code_coverage.py (35 passed)
- python -B -m unittest discover -s tests/unit -p test_functional_coverage.py (25 passed)
- python -B -m unittest discover -s tests/unit -p test_coverage_scope_guard.py (2 passed)

Existing viewers and import contracts remain in use. No EDA tool run was performed.
