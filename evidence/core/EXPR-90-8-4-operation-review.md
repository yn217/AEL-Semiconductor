# 90章 §8.4 / #284 演算規則候補

既存 `expression_engine.apply` と `prev` を再利用した。専用 `expression_operation_review.py` は対応文法版を確認し、片方が未取得でも既知の型違反とゼロ除算を隠さない。欠落値を補完しない。

固定対照で整数の丸め・余り、UInt 負値、関数境界、4-state 比較・反転、Bool の三値論理、単位換算、Enum・clock domain 不一致、版違い、過去サンプル欠落を確認した。既存演算器の結果を使用し、仕様にない Bits 算術は unsupported とする。

Windows 10 (10.0.19045)、Python 3.10.9 で以下が成功した。

```powershell
$env:PYTHONPATH='src;tests;.'
python -B -m unittest discover -s tests/unit -p test_expression_operation_review.py
python -B -m unittest discover -s tests/unit -p test_expression_engine.py
```

新規 3 件、既存 65 件。演算単体の候補確認まで。全式の型検査、実データ統合、独立受入は未確認。前節の EvalResult 変換における X/Z と unknown の不整合は別途残る。
