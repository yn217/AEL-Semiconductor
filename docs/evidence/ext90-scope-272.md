# 90章 §8.1 式の対応範囲

## 確認済み

仕様基準 `89f94d3`、作業時 HEAD `1734e17c3fa1776131f9071514d20a173cbe65f3`。Windows、Python 3.10.9。固定入力は整数比較、後続構文、Bits 算術、異なる言語・profile、RTL と M2 predicateText。

```powershell
python -m unittest discover -s tests/unit -p test_expression_scope_candidate.py
python -m unittest discover -s tests/unit -p test_expression_engine.py -k ExpressionEngineScopeTests
```

専用候補3件、既存スコープ試験10件成功。既存 sael-expr-v1 エンジンを再利用し、profile 未確定・不一致は unknown。RTL と predicateText は仕様式パーサへ渡さないことを確認した。

## 残件

呼出側から渡す source kind と profile の信頼できる由来、実際の Workbench 接続、SV adapter の型・変換供給は未確認。全面試験と独立受入は未実施。正式文法や schema の変更は行っていない。
