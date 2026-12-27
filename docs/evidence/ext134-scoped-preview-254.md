# EXT-134 版間 Coverage 比較

#254 の限定プレビュー。Windows / Python 3.10.9、基準 HEAD `07e4c94b`。
既存 Coverage 差分を利用し、project/profile/instance/metric/tool/run plan/
計測設定/サンプル規則/集約規則を固定して比較する。
snapshot と manifest は版別に保持。義務参照が異なる bin は共通 hit 差分から
除外し、追加・削除・対象外・未計測・hit 増減を別集計する。
不完全 inventory の欠落を削除としない。

```sh
python -B -m unittest discover -s tests/unit -p test_coverage_delta_scoped.py -v
python -B -m unittest discover -s tests/unit -p test_coverage_delta.py -v
```

新規5件、既存13件成功。固定合成対照で分母変更、相殺される hit 増減、
義務変更、対象外、未計測、異 profile/metric/run plan、部分取得を確認。
実 coverage tool、意味同値・split/merge 審査、独立受入は未実施。
共有 UI/API、正式 schema、正本は変更していない。
