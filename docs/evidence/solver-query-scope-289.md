# 91章 §8.3 クエリ構成

## 確認済み

仕様基準 `89f94d3`、実行時 HEAD `36e749ebd2a2549690822d229bde8d8ddcad7af6`。Windows、Python 3.10.9。固定モデル S/P、3 bit の x と Bool 期待を使用。

```powershell
python -m unittest discover -s tests/unit -p test_solver_query_scope_candidate.py
python -m unittest discover -s tests/unit -p test_solver_query_composition.py
```

候補4件と既存2件成功。空領域、異 profile、期待値の一致・不一致・時点差、空 gap、方向付き包含を確認した。

## 残件

既存 adapter が D と承認済み A の整合を先に検査する。候補は比較可能な期待値の参照を既存形式へ変換する。型・時点の由来と承認の保証、実プロジェクト接続、独立受入は未確認。全面試験は実行していない。
