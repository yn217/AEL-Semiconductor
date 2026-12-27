# EXT-150 / #267 マニフェスト候補の確認

固定の架空マニフェストを `plugin_manifest.Registry` に登録して検査した。対象は ID、版、SDK・ホスト互換性、能力、要求権限と重複。登録は権限を付与しない。入力は `bundled_descriptors()` が返す独立したコピーに限定した。

有効な候補のみが `cdc.detect` の提供元に登録された。重複 ID・版、不正 ID、不正 SemVer、未知の能力、既定拒否の権限、非対応 SDK は拒否された。旧ホスト版でも登録されないことを確認した。プロセス起動を禁止するモックを使った。

実行環境は Windows 10 (10.0.19045)、Python 3.10.9。以下を実行して両方成功した。

```powershell
$env:PYTHONPATH='src;tests;.'
python -B -m unittest discover -s tests/unit -p test_ext150_bundled_manifest_review.py
python -B -m unittest discover -s tests/unit -p test_plugin_manifest.py
```

新規 2 件、既存 7 件。マニフェストの登録のみを対象とし、実行隔離、結果検証、実権限の遮断、独立レビューは未確認。正式契約と原本は変更していない。
