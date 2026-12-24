# 複合要求の RTL 比較

ページ化された比較で関連範囲を明示選択した場合は、関連線の要求に
`onlyAnchor` を指定します。Core はアンカーの逆引きから対象リンクを取得し、
要求の所有範囲とレビュー状態を確認します。関連バーの表示用先頭20件に
描画対象が含まれない場合も、指定範囲の原文に関連線を結びます。
対象試験は `python -B -m unittest discover -s tests -p test_trace_edge_inverse.py` です。

同期 FIFO の REQ-FIFO-003 で、子要求の4つの候補範囲を選択し、原文・関連線・正確な RTL 範囲を確認しました。候補は未承認のままです。1280×720でコード領域の高さも検査します。

- [ダーク](../evidence/browser/composite-trace/dark.png)
- [ライト](../evidence/browser/composite-trace/light.png)

サーバー起動後に `node tests/workbench_fifo_full_browser.cjs` を実行します。接続先は `AEL_WORKBENCH_URL`、画像出力先は `AEL_SCREENSHOT_DIR` で指定できます。

`node tests/workbench_fifo_reverse_trace_browser.cjs` で RTL 起点の逆引き、`node tests/workbench_pattern_compare_browser.cjs` で仕様・パタン・SVA・テストコード間の移動と仕様位置の保持を確認します。
