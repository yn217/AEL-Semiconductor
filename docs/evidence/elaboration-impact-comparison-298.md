# 92章 §8.5 変更影響

## 確認済み

仕様基準 `89f94d3`、実行時 HEAD `62146d7062124b89064101f43da11f03e044da37`。Windows、Python 3.10.9。固定入力は top/leaf の二ファイル、include なし、define A、parameter W。比較対照では leaf と top の意味 digest、行位置、define/parameter/filelist を変更した。

```powershell
python -m unittest discover -s tests/unit -p test_elaboration_impact_comparison_candidate.py
python -m unittest discover -s tests/unit -p test_elaborated_design.py -k ChangeImpactTests
python -m unittest discover -s tests/unit -p test_elaborated_design.py -k StagedImpactTests
```

候補3件、既存変更影響6件、段階別10件成功。既存の段階別無効化と再解決候補を利用し、全再解析側で変化した instance が影響集合に含まれない場合を検出した。

## 残件

候補の全再解析 digest は固定 fixture で供給した。実 frontend の全再解析との同一条件比較、意味 digest の定義と完全性、承認の扱いの独立確認は未実施。増分公開は無効のまま。全面試験と独立受入は実施していない。
