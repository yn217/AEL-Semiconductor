# 3ペイン比較のブラウザ確認

同期FIFOを使用し、2560×1440のEdgeで仕様・RTL・検証パタンの配置と、SVA比較への復帰を確認する対象試験です。画像は実際の画面操作から取得したものです。

- [ダーク](../evidence/browser/three-pane/dark.png)
- [ライト](../evidence/browser/three-pane/light.png)

ローカルサーバー起動後、Playwright と Chromium または Edge を用意して実行します。

```powershell
$env:AEL_WORKBENCH_URL='http://127.0.0.1:8765/'
node tests/workbench_three_pane_browser.cjs
```

`PLAYWRIGHT_MODULE` と `CHROMIUM_EXECUTABLE` で既存のインストール先を指定できます。`AEL_SCREENSHOT_DIR` を指定すると画像を保存します。画面配置と比較モード復帰を検査する試験で、他の操作の受入判定は別途必要です。
