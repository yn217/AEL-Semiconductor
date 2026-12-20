# 複合要求の RTL 比較

同期 FIFO の REQ-FIFO-003 で、子要求の4つの候補範囲を選択し、原文・関連線・正確な RTL 範囲を確認しました。候補は未承認のままです。1280×720でコード領域の高さも検査します。

- [ダーク](../evidence/browser/composite-trace/dark.png)
- [ライト](../evidence/browser/composite-trace/light.png)

サーバー起動後に `node tests/workbench_fifo_full_browser.cjs` を実行します。接続先は `AEL_WORKBENCH_URL`、画像出力先は `AEL_SCREENSHOT_DIR` で指定できます。

`node tests/workbench_fifo_reverse_trace_browser.cjs` で RTL 起点の逆引き、`node tests/workbench_pattern_compare_browser.cjs` で仕様・パタン・SVA・テストコード間の移動と仕様位置の保持を確認します。
