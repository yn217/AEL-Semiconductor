# #359 性能・帯域・Latency 受入試験

- 対象 docs/48 §7、§9.5。確認時 HEAD `b233fe71`、Windows / Python 3.10.9 / Node.js 24.18.0。
- 48-AT-01〜05、PERF-D01〜D05 を隔離 fixture で確認。理論値は Decimal の独立算術、50% 受付の実測値、最大/平均、窓欠落、異 domain の合算拒否を区別する。
- 48-AT-04 は実際の viewer 設定・描画・選択 callback を DOM 模擬で実行し、原文/RTL/パタンの anchor 選択を確認。逆引き用 `performanceItemsForAnchor` は明示 anchorRefs のみ参照する専用 helper。
- `python -m unittest discover -s tests/acceptance -p test_performance_scoped_acceptance.py -v` は 10 件成功。skip / xfail は追加していない。
- 逆引き helper の製品 UI/配信への接続は未実施。既存の performance-contract.mjs と viewer_paths.py に接続し、原文選択時の逆移動を実ブラウザで確認する必要がある。実ブラウザ試験は未実施。Playwright は環境に未導入。
- 全体試験、独立レビューは未実施。仮仕様の試験結果であり製品測定や受入承認は示さない。
