# #313 / IP接続比較の表示

既存階層画面・版固定接続API・Viewerを利用。版不明/不一致の判定と
リンクを抑止し、明示的な仕様/SVA anchorがある場合に原文へ移動する。
RTLは登録anchorを優先し、ない場合は登録ファイルを開く。
元の階層配置は変更しない。

Windows / Node v24。既存Python Playwright同梱driverとインストール済みChromiumを使用。
```powershell
node tests/interface_contract.mjs
# PLAYWRIGHT_MODULE に playwright/driver/package、CHROMIUM_EXECUTABLE に既存 chrome.exe を指定
node tests/workbench_interface_contract_browser.cjs
```

Node単体と実ブラウザDOM・選択ログ試験成功。ブラウザ試験は隔離fixture。
実プロジェクトの仕様/SVA参照の自動生成と原文到達の独立受入は未実施。
