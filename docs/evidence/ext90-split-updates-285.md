# 90章 §8.5 条件分割と更新

## 確認済み

仕様基準 `89f94d3`、実行時 HEAD `6cd34cbc9ae43ce58ac796149c6391297ef59ccb`。Windows、Python 3.10.9。固定入力は S1/P1/clkA の sampled 値。対照では優先根拠、profile、snapshot、clock domain を変更した。

```powershell
python -m unittest discover -s tests/unit -p test_expression_update_evidence_candidate.py
python -m unittest discover -s tests/unit -p test_expression_engine_exploration.py
```

候補3件と既存探索36件成功。既存分割の Bool、整数境界、Enum、交差判定、domain 時点の試験を再利用した。候補は同じ sample からの複数更新、根拠のない競合、異なる版・domain の拒否を確認した。

## 残件

優先根拠の承認と入力 bindings の版保証は呼出側の責務。merge 規則の評価、実際の検証義務登録と Workbench 接続、独立受入は未実施。全面試験は実行していない。
