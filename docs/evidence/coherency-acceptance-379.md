# #379 Coherency acceptance

- Base observed: `a39b0a25363eebc66a9472f288a1eb093886450e`.
- Windows PowerShell, Python unittest and Node test runner.
- `$env:PYTHONPATH='src'; python -m unittest discover -s tests/acceptance -p 'test_coherency_379.py' -v`
  passed 9 tests.
- `node --test tests/coherency-379.test.mjs` passed 2 tests.
- The independent fixture expectations cover normal and fault cases,
  line permissions, undefined transitions, dirty data sources, barriers,
  stale observations and distinct lines. The isolated DOM tests check
  explicit source callbacks and reverse row lookup.
- An attempted run of the older `test_coherency_contract_acceptance.py`
  was interrupted at its whole-repository file scan. It has no complete
  result from this run.

Fixtures are hypothetical. Browser interaction and independent acceptance
review remain unverified.
