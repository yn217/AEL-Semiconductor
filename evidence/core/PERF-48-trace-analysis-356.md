# #356 性能測定解析

仕様根拠は docs/48 §9.2。課題基準は `main@89f94d3`、作業時 HEAD は
`b233fe713089629de1404b93c841e9ed5bd20cd4`。

専用 `sael.core.performance_trace_analysis` は既存の帯域、latency、
percentile 判定を利用し、受理済み payload のみを明示された測定窓で集計する。
窓の境界、未完了処理、warmup 完了、timebase、snapshot/profile を要求する。
異 domain の cycle は周波数と共通 timebase に対する offset が必要。
未観測の response と未完了を区別し、未判定の latency を別に返す。
理論ピークは既存の `theoretical_peak` で別計算し、平均・最大・percentile を分離する。

Windows、Python 3.10.9。
`python -m unittest discover -s tests/unit -p test_performance_trace_analysis_356.py -q`
は 4 件成功。
`python -m unittest discover -s tests/unit -p test_performance_contract.py -q`
は 11 件成功。全体試験は未実行。

仮 fixture で 32 GB/s 理論と 16 GB/s 実測、未受理除外、基準時刻、
cross-domain、窓境界、未完了、旧版の拒否を確認した。実製品の測定結果は含まない。
独立レビュー前の候補。
