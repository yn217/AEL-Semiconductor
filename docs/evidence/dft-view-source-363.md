# #363 DFT view and source comparison

- Base observed: `b233fe713089629de1404b93c841e9ed5bd20cd4`.
- Environment: Windows PowerShell, Python unittest, Node test runner.
- Existing DFT tables, pinned read API and common source navigation are reused.
  Report and specification anchors remain separate. Stale or unpinned views
  cannot navigate to the current source using their old anchors.
- `$env:PYTHONPATH='src'; python -m unittest discover -s tests/unit -p 'test_dft_report_source.py' -v`
  passed 2 tests.
- `node --test tests/dft-source-comparison.test.mjs tests/dft-contract.test.mjs`
  passed 9 tests.

Tests use hypothetical records. Browser E2E and independent review remain
outstanding. Formal API/schema changes are outside this work.
