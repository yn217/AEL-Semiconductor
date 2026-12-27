# #270 EXT-151 テンプレートIPカタログ

既存実装 `src/sael/core/template_ip_catalog.py` の Catalog / compare_versions を利用する。#44 の既存実装と合格条件が重なるため、製品側のカタログ実装を追加しない。専用の固定fixture実行器は参照のみ。

## 再現

Windows、Python 3.10.9。合成 sync_fifo 1.0 / 2.0 / 3.0、入力 DEPTH=16、single_clock=true。

| コマンド | 結果 |
| --- | --- |
| `python tools/ext151_catalog_preview.py` | 成功。1.0 incompatible / CAT-004、2.0 compatible、3.0 unknown / CAT-001（gray@1.0 不足） |
| `python -m unittest discover -s tests/unit -p test_ext151_catalog_preview.py -v` | 1件成功。固定結果と再実行の一致 |
| `python -m unittest discover -s tests/unit -p test_template_ip_catalog.py -v` | 9件成功。2版比較、種別適用外、不足依存、循環、変更隔離、ポート・仮定・失効を確認 |

実IP導入、置換、外部取得、承認、検証PASS判定は行わない。互換判定は検証実行結果を意味しない。ライセンス・権限・実装成果物の適用、独立受入は未確認。製品への追加接続はなし。
