# #361 DFT analysis rules

- Base observed: `b233fe713089629de1404b93c841e9ed5bd20cd4`.
- Environment: Windows PowerShell, Python unittest.
- Existing `sael.core.dft_contract` supplies mode exclusion, clock/reset
  switch, scan phase, memory allocation, independent event expectations,
  result classification and coverage separation. The new scoped analysis
  adapter calls those rules with pinned observations and rejects stale scope.
- `$env:PYTHONPATH='src'; python -m unittest discover -s tests/unit -p 'test_dft_scoped_analysis.py' -v`
  passed 5 tests.
- `$env:PYTHONPATH='src'; python -m unittest discover -s tests/unit -p 'test_dft_contract.py' -v`
  passed 24 tests.

Fixtures are hypothetical. Results describe analysis of supplied observations,
not ATPG or MBIST execution. No formal schema/API or UI changes are included.
Independent review and product evidence remain outstanding.
