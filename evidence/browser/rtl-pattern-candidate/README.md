# RTL・検証パタンの候補比較

同期 FIFO の未承認候補を明示操作で表示した Edge の画面。要求を切り替えると
候補表示を解除し、手動ファイル選択と承認済み追従を別に扱う。

- [ダーク](candidate-dark.png) — SHA-256 `b249e981f0bdf0a7ee30272825ce08706077ab0994a20e8e55814e5d2a7c4747`
- [ライト](candidate-light.png) — SHA-256 `9ad39252ca926a355fc5fa92e868b9a51ec7d0772cc92e6498eb988c288d0007`

```powershell
$env:SAEL_CANDIDATE_EVIDENCE='evidence/browser/rtl-pattern-candidate'
python tests/browser_rtl_pattern_preset.py
Remove-Item Env:SAEL_CANDIDATE_EVIDENCE
```
