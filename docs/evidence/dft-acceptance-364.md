# #364 DFT acceptance

- Base observed: `b233fe713089629de1404b93c841e9ed5bd20cd4`.
- Windows PowerShell, Python unittest.
- `$env:PYTHONPATH='src'; python -m unittest discover -s tests/acceptance -p 'test_dft_364_acceptance.py' -v`
  initially ran 10 tests with 1 failure. After connecting explicit RTL and
  verification pattern references through Core and the DFT view, 11 tests pass.
- The viewer provides source navigation and a return button to restore the
  selected DFT row. Multiple references remain individually selectable.
  Bidirectional browser navigation remains unverified. The older acceptance
  test now checks the supplied references without expectedFailure.
- `node --test tests/dft-364-navigation.test.mjs tests/dft-source-comparison.test.mjs tests/dft-contract.test.mjs`
  passed 10 tests.
- `$env:PYTHONPATH='src'; python -m unittest discover -s tests/acceptance -p 'test_dft_contract_acceptance.py' -v`
  passed 13 tests.
- 49-AT-01, 02, 03, 05 and DFT-D01 through D05 passed on synthetic fixtures.
  No product execution or independent acceptance review is claimed.
