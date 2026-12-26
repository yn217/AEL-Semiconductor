# SEC-007 原子要求レビューの検証

`python -B -m unittest discover -s tests -p test_source_coverage_browser.py` を
`SAEL_BROWSER_TEST=1`、`SAEL_ATOMIC_SCREENSHOT_DIR=evidence/browser/atomic` で実行。
実ブラウザで原文引用の強調と関連線を確認した。画面証跡は
`evidence/browser/atomic/atomic-{dark,light}.jpg`。既存の探索画面操作も同じ試験で確認した。

`python -B tests/benchmark_requirement_atoms.py` の Windows 実測結果。
合成 FIFO 分解の構造検査とインメモリ SQLite 保存を含む。AI 呼び出しは含まない。
RSS はプロセス全体の累積ピークで、各行の時間はその行の処理時間。

| グループ | 草案 | 未確定フィールド | 指摘 | 秒 | peak RSS MiB |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 500 | 1500 | 5500 | 0 | 0.53 | 19.1 |
| 1000 | 3000 | 11000 | 0 | 1.07 | 20.8 |
| 2000 | 6000 | 22000 | 0 | 2.68 | 23.5 |

自然言語の意味等価性や大規模実プロジェクト全体の処理性能を保証する測定ではない。
