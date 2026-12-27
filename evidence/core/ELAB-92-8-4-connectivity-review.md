# 92章 §8.4 / #297 接続・依存レビュー候補

既存 `elaborated_design.connection_ir`、`classify_process`、`classify_driver_load` を再利用する。専用 `connectivity_contract_review.py` は接続状態・方向・bit mapping 参照・原文 span・snapshot/profile を照合する。不完全な依存を unknown のまま保持し、構造関係を実時間伝搬として扱わない。

固定 SV の continuous/NBA、clock/reset/guard、連結・part-select、動的 index、inout、不正 endpoint、span・版違いを検査した。reset を含む例の読み取りは既存抽出器が完全と証明できないため unknown とした。

Windows 10 (10.0.19045)、Python 3.10.9 で以下が成功した。

```powershell
$env:PYTHONPATH='src;tests;.'
python -B -m unittest discover -s tests/unit -p test_connectivity_contract_review.py
python -B -m unittest discover -s tests/unit -p test_elaborated_design.py
```

新規 3 件、既存 149 件。function・alias・blackbox 等の完全な抽出、実データの網羅性、独立受入は未確認。
