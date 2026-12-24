# RTLと検証パタンの比較

同期FIFOのDEMO fixtureを1920×1080のEdgeで表示した。要求を選択し、
「RTL / 検証パタン」を選んでRTLを左、検証パタンを右に表示した。
承認済みRTLリンクがない場合はファイル選択で指定する。仕様 / RTLへの復帰も試験する。

- [ダーク](rtl-pattern-dark.png) — SHA-256 `8168845943e124232fc9387ab5331b5a84ea454d6d03f98f2ef85c322c3c6ace`
- [ライト](rtl-pattern-light.png) — SHA-256 `3cbba09974b3b7cf09f785af2b91753a0ace50079c032536f7573afb0f2681be`

```powershell
$env:SAEL_UI_EVIDENCE='evidence/browser/rtl-pattern-preset'
python tests/browser_rtl_pattern_preset.py
Remove-Item Env:SAEL_UI_EVIDENCE
```
