# 91章 v0.32 条件分割・高次探索

## 確認済み

仕様基準 `89f94d3`、実行時 HEAD `8220c182a5bc53474a5fe6f0e891cc295284ae13`。Windows、Python 3.10.9。固定入力は partition-exploration-vectors/cases、FIFO decision/sequence oracle。

```powershell
python -m unittest discover -s tests/unit -p test_partition_semantics_292.py
python -m unittest discover -s tests/unit -p test_solver_reachability_exploration.py
node tests/contracts/check_partition_exploration.mjs
```

意味試験28件、既存探索12件成功。Node 参照ベクタ10件成功。PE-01〜26 の各観点を既存区間・探索・solver 関数または固定 FIFO oracle に照合した。FIFO の確認は仕様由来 fixture の整合と期待列の確認に限定する。

## 残件

PE-19 は純関数 cursor の例外時不変を確認する。永続 transaction の障害復旧、実 RTL、正式 schema/API/DDL 統合、独立受入は未検証。参照ベクタ照合では端点の追加分割を許容し、区間の被覆と必要な切断点を検査する。全面試験は実行していない。
