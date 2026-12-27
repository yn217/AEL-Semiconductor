# EXT-150-B 偽Pluginホスト

## 確認済み

仕様基準 `89f94d3`、実行時 HEAD `894d41de930ff5f3f8246102685bc97dbf7eceae`。Windows、Python 3.10.9。対象は同梱 `fake_plugin.py` v1.0.0 のみ。LF 正規化 SHA-256 は `6a3561614b6af2d025c4870c98996c0b19c09ac5feb57d2672dfee0cbc9ed25e`。Windows 作業コピーの生バイト SHA-256 は `dee98a16e7b0aee7178d2f6216d9b82500bbdd4c25b9048ed3f9a1b2991345ae`。実行時には生バイトを既存ホストにも固定する。

```powershell
python -m unittest discover -s tests/unit -p test_fake_plugin_host_probe.py
python -m unittest discover -s tests/unit -p test_plugin_host_fake.py -k test_committed_evidence_matches_fixture
```

候補3件、既存の作業コピー証跡照合1件成功。正常、異常終了、途中終了、部分応答、timeout、サイズ超過、上限違反、fixture 不一致を確認した。既存ホストから stdout/stderr の未クローズを示す ResourceWarning が出た。

## 残件

既存のコミット済み証跡は生バイトのハッシュを記録しており、LF checkout では一致しない。候補の正規化ハッシュ照合はこの差を区別する。既存証跡とホスト本体は変更していない。OS の権限隔離、ネットワーク遮断、外部 Plugin、本番実行、独立受入は未検証。
