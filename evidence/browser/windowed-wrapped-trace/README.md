# 折り返し仕様の関連線

同期 FIFO の DEMO を Edge で表示し、候補プレビューの関連線を記録した。
試験は一時的な DOM 上の長い仕様行をスクロールし、同じ行範囲内でも
関連線の表示更新が発生することを確認する。原文ファイルは変更しない。

- [ダーク](windowed-trace-dark.png) — SHA-256 `4021206844c8b71414007ce541b946ea5596da487704adcdd42ae326ed640147`
- [ライト](windowed-trace-light.png) — SHA-256 `dd489b842347589ff922a6870d8e1b97eb7d6736fcd27b5b74a9b5e711a6a917`

```powershell
$env:SAEL_UI_EVIDENCE='evidence/browser/windowed-wrapped-trace'
python tests/browser_trace_wrapped.py
Remove-Item Env:SAEL_UI_EVIDENCE
```
