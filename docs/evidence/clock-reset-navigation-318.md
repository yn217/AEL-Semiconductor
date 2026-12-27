# #318 / CDC・RDCドメイン画面

既存の版固定API・domain matrix・crossing表示を再利用。
snapshot/profileが違う応答を拒否し、旧版の未割当リンクを無効化した。
同じclock名だけでは共通cycleとせず、明示された同一domainも要求する。
回路、宣言、原文、証跡の未リンクは未リンクのまま保持する。

Windows / Node v24、既存Python Playwright driver / Chromium。
```powershell
node tests/clock_reset_domain_view.test.mjs
# PLAYWRIGHT_MODULE と CHROMIUM_EXECUTABLE を指定
node tests/workbench_clock_reset_domain_browser.cjs
```

Node単体と隔離fixtureのブラウザDOM・操作ログ試験成功。
実プロジェクトのSDC/同期回路リンクと独立受入は未確認。
