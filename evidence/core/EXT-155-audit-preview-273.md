# #273 EXT-155 整合監査の集約

既存の `src/sael/analysis/consistency_audit_ledger.py` を再利用する。#106 の既存実装に未処理・確定違反・承認済み例外の区別があり、製品側に重複実装しない。

## 再現

Windows、Python 3.10.9。固定合成 plan p1、入力 digest d、attempt 1。52対象のうち50件に応答し、K03 を確定違反、K01 を重複応答とする。

| コマンド | 結果 |
| --- | --- |
| `python tools/ext155_audit_preview.py` | 成功。processed=50、pending/requeue=K51,K52、confirmedViolationKeys=K03、partial / nonconforming。52件全pass対照は complete / scoped_conformant |
| `python -m unittest discover -s tests/unit -p test_ext155_audit_preview.py -v` | 1件成功 |
| `python -m unittest discover -s tests/unit -p test_consistency_audit_ledger.py -v` | 6件成功。旧版・重複・証跡不足・例外の固定ベクタを確認 |

常時実行、正本修正、外部送信、権限を伴う実運用、独立受入は未実施。対象段階と権限設計の決定は親Issue #106 のレビュー対象。
