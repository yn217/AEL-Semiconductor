# SEC-017 独立抽出比較の測定

Windows 10 / Python 3.10.9 で `python -B tests/benchmark_extraction_compare.py` を実行した。
合成原文と独立した期待ラベルを使用し、候補の条件差と対応付けを比較した。

| ページ | 候補 | 対応対 | 条件差 | 比較秒 | 保存秒 | DB MiB | peak RSS MiB |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 500 | 1000 | 500 | 50 | 0.32 | 0.07 | 1.2 | 30.9 |
| 1000 | 2000 | 1000 | 100 | 0.63 | 0.13 | 2.4 | 39.5 |
| 2000 | 4000 | 2000 | 200 | 1.21 | 0.30 | 4.8 | 57.2 |

保存測定は比較結果を簡略 SQLite テーブルに保存する費用を示す。実運用の全台帳更新時間は含まない。形式的比較は有界の二状態モデルに限る。

実ブラウザで独立した二つの Pass の結果を比較し、項目別差分を確認した。
証跡は `evidence/browser/compare/`。実行コマンドは `SAEL_BROWSER_TEST=1 python -B -m unittest discover -s tests -p test_source_coverage_browser.py` 相当の PowerShell 環境変数指定。
