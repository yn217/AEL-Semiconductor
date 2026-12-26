# SEC-018 独立レビューの測定

Windows 10 / Python 3.10.9。 `python -B tests/benchmark_gap_review.py` を実行。
1ページ1原文、抽出観点1、レビュー30観点、Reverse / Blind の合成義務を使用した。

| ページ | 義務 | 計画・保存秒 | 構造検査秒 | DB MiB | peak RSS MiB |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 500 | 30000 | 2.29 | 0.32 | 9.8 | 63.1 |
| 1000 | 60000 | 4.72 | 0.62 | 19.6 | 103.9 |
| 2000 | 120000 | 10.12 | 1.20 | 39.2 | 189.8 |

構造検査は合成 NO_FINDING の検査で、AI の検出精度や全結果の永続化時間を測定していない。
再レビューの状態遷移は test_review_workbench.py で検証した。
実ブラウザの盲検入力表示は evidence/browser/gap-review/ に記録した。
