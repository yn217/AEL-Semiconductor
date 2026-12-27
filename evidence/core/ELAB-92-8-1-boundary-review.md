# 92章 §8.1 / #294 Adapter 境界候補

既存 `elaboration_adapter` の profile 正規化、入力 digest、Adapter の結果型を利用する。専用 `elaboration_boundary_review.py` は固定入力と probe 結果に対して結果を照合する。パーサは起動せず、L1 を L3 に昇格しない。

固定 profile P、compilation unit U、`a.sv`・`b.sv`・`lib.sv` と合成 runner を使用。include/define 順、ライブラリの digest、shell 展開拒否、profile・parser 版違い、未取得ファイル、不正な quality/scope を確認した。

Windows 10 (10.0.19045)、Python 3.10.9 で以下が成功した。

```powershell
$env:PYTHONPATH='src;tests;.'
python -B -m unittest discover -s tests/unit -p test_elaboration_boundary_review.py
python -B -m unittest discover -s tests/unit -p test_elaboration_adapter_profile_boundary.py
python -B -m unittest discover -s tests/unit -p test_elaborated_design_model.py
```

新規 3 件、既存 3 件と 29 件。実パーサの L3 対応、実環境のプロセス隔離、正式 schema 統合、独立受入は未確認。
