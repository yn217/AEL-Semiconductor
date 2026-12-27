# #300 / 37 §8.1 CSRデータ型

既存 contracts/schemas/register-map-candidate.schema.json と
semiconductor_model.validate_register_map / reset_bits を再利用。
検証済み候補からのみフィールド表示を作り、resetKnownMask=0 は None とする。
別profileや未解決anchorのある入力は値を公開しない。

Windows / Python 3.10。

```powershell
$env:PYTHONPATH='src;.'
python -B -m unittest discover -s tests/unit -p test_register_field_projection.py
```

1件成功。正式schema統合、実RTLからの推定、独立受入は未実施。
