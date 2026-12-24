# 仕様表セルの選択

同期FIFOのDEMO fixtureを使い、1920×1080のEdgeで仕様表セルを選択した画面です。続いて関連付けと要求草案のダイアログが開くことを確認しています。草案の承認や検証実行の証跡ではありません。

- [ダーク](selected-cell-dark.png) — SHA-256 `167526ac5930911915d64b1fa68b41fa4e0743f24ee4a0982bbc519d0de8bdec`
- [ライト](selected-cell-light.png) — SHA-256 `760763c78eb3faded9fbb0e93f662fb344d79245f4bbb1150800383e44d72858`

PowerShellで再取得できます。

```powershell
$env:SAEL_UI_EVIDENCE='evidence/browser/spec-cell-draft'
python tests/viewer_spec_selection.py
Remove-Item Env:SAEL_UI_EVIDENCE
```
