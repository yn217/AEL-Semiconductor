# #375 Coherency data model

- Base observed: `a39b0a25363eebc66a9472f288a1eb093886450e`.
- The existing candidate schema and loader cover the four §9.1 record types.
  The dedicated scope adapter resolves anchor and instance catalogs only
  within the requested snapshot and profile. Missing catalogs remain
  unchecked. Nested unknown permissions and barrier fields remain unknown.
- Windows PowerShell, Python unittest.
- `$env:PYTHONPATH='src'; python -m unittest discover -s tests/unit -p 'test_coherency_model_scope375.py' -v`
  passed 4 tests.
- `$env:PYTHONPATH='src'; python -m unittest discover -s tests/unit -p 'test_coherency_contract_model.py' -v`
  passed 27 tests.

Fixtures are synthetic. Record classes and approval states are retained as
supplied. Validation grants no approval. Formal schema adoption and independent
review remain separate.
