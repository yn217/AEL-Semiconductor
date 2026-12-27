# #374 Transaction ordering acceptance

- Base observed: `be28f855f9895329e0606d478df5e281c4933d51`.

- Windows PowerShell, Python unittest and Node test runner.
- `$env:PYTHONPATH='src'; python -m unittest discover -s tests/acceptance -p 'test_transaction_ordering_374.py' -v`
  passed 9 tests.
- `node --test tests/transaction-ordering-374.test.mjs` passed 2 tests.
- `$env:PYTHONPATH='src'; python -m unittest discover -s tests/acceptance -p 'test_transaction_ordering_acceptance.py' -v`
  passed 38 existing tests.
- The hand-written oracles exercise normal and faulty order, ID reuse,
  duplicate responses, reset, outstanding boundaries, unknown rules and
  stale scope. Viewer tests use an isolated DOM and explicit anchor IDs
  to check forward callbacks and reverse lookup.

Fixtures are hypothetical. Real browser navigation and independent review
remain unverified.
