# 38章 §8.2 / #306 数値解析規則候補

既存 `datapath_numeric` の範囲・丸め・overflow・float scope・Bits 判定を再利用する。専用 `numeric_rule_review.py` は snapshot/profile/仕様版を照合し、数学的範囲と段ごとの精度結果を分離して返す。

固定 4bit signed の積和範囲、数学値と飽和後の値、正負の nearest-even tie、wrap と飽和の差、未指定規約、未採用 float、Bits 未評価/外部 oracle、版違いを確認した。oracle の参照は実行を意味しない。

Windows 10 (10.0.19045)、Python 3.10.9 で以下が成功した。

```powershell
$env:PYTHONPATH='src;tests;.'
python -B -m unittest discover -s tests/unit -p test_numeric_rule_review.py
python -B -m unittest discover -s tests/unit -p test_datapath_numeric.py
python -B -m unittest discover -s tests/unit -p test_datapath_numeric_scope_boundary.py
```

新規 3 件、既存 34 件と 3 件。実 RTL の数値比較、外部 oracle 実行、浮動小数点の網羅的評価、独立受入は未確認。
