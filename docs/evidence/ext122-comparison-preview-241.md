# EXT-122 帯域・Latency 比較

#241 の限定実装。Windows / Python 3.10.9、基準 HEAD `07e4c94b`。
`sael.analysis.performance_comparison_preview.compare_pinned` は既存の
性能契約検証と `performance_comparability.compare` を利用する。
各側に Metric、Workload、MeasurementWindow、Measurement と
snapshot/profile を指定する。SI/IEC 換算は有理数、cycle は clock domain と
必要な換算根拠を明示する。負荷、区間、観測点が異なる場合は根拠が必要。

```sh
python -B -m unittest discover -s tests/unit -p test_performance_comparison_preview.py -v
python -B -m unittest discover -s tests/unit -p test_performance_comparability.py -v
```

新規5件、既存9件成功。単位換算、異なる負荷・窓・イベント、欠落、
異次元、cycle、古い版を合成入力で確認した。
接続先候補は既存性能ビューの比較要求。共有 UI/API は変更していない。
入力の workload/window と measurement の対応付けは呼出元の明示入力に依存する。
実測性能、独立受入、校正、正式 schema/API/DDL の変更は未実施。
