# 39章 §7.1 / #310 インターフェース型候補

既存の `interface-contract-candidate.schema.json` と `check_interface_contracts` を再利用する。専用 `interface_bundle_review.py` は指定 profile/snapshot と参照レジストリの有無を照合する。参照未確認は unknown とし、型検証を承認に変換しない。

固定の InterfaceDefinition、Channel、Endpoint、Binding、Clause を使用。正常、未提供の参照台帳、異版・異 profile、不正 limit、重複 ID、未解決 endpoint を確認した。

Windows 10 (10.0.19045)、Python 3.10.9 で以下が成功した。

```powershell
$env:PYTHONPATH='src;tests;.'
python -B -m unittest discover -s tests/unit -p test_interface_bundle_review.py
python -B -m unittest discover -s tests/unit -p test_interface_contract_model.py
```

新規 3 件、既存 26 件。実プロジェクトの anchor/instance の検証、正式 schema 統合、独立受入は未確認。
