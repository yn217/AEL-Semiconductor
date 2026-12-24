# 承認済み RTL と検証パタンの追従

同期 FIFO の一時コピーで RTL リンク 2 件をレビュー承認し、Edge の
1920×1080 で比較した。要求切替時の RTL 追従、承認リンクがない要求の
表示、仕様比較への復帰を確認する。承認は試験用コピーに限定する。

- [ダーク](linked-rtl-pattern-dark.png) — SHA-256 `c969fe4dddc78c328118f21bb7f28440d7043c2f09223132529ecb890281c9ba`
- [ライト](linked-rtl-pattern-light.png) — SHA-256 `66365311e46f77a39a83453011f59ae14de807bee2953317ef64a13708d3bf11`

```powershell
$env:SAEL_UI_EVIDENCE='evidence/browser/linked-rtl-pattern'
python tests/browser_linked_rtl_pattern.py
Remove-Item Env:SAEL_UI_EVIDENCE
```
