# #370 Transaction ordering data model

- Base observed: `be28f855f9895329e0606d478df5e281c4933d51`.
- Existing candidate schema and `load_transaction_ordering` define and validate
  TransactionContract, OrderingRule and TransactionInstance. They retain
  explicit unknown and notApplicable values, source anchors, revision,
  profile, snapshot and instance scope.
- The new catalog adapter checks external anchors, instance paths and
  explicitly scoped event references. Missing catalogs remain unchecked.
  Validation produces candidates without approval.
- Windows PowerShell, Python unittest.
- `$env:PYTHONPATH='src'; python -m unittest discover -s tests/unit -p 'test_transaction_ordering_scoped_catalog.py' -v`
  passed 4 tests.
- `$env:PYTHONPATH='src'; python -m unittest discover -s tests/unit -p 'test_transaction_ordering_model.py' -v`
  passed 14 tests.

The fixtures are synthetic. Formal schema adoption and independent review
remain separate.
