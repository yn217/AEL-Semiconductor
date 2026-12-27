# #282 EXT-150-C Plugin 出力の候補検証

既存 `src/sael/core/plugin_candidate.py` の validate を再利用。隔離ホスト応答の固定文字列を入力し、候補の原文・版・Plugin ID と未承認状態を確認する。実 Plugin は起動しない。

## 再現

Windows、Python 3.10.9。Plugin ael.analyzer.cdc 1.0.0、snapshot SNAPSHOT-00231、capability cdc.detect。

| コマンド | 結果 |
| --- | --- |
| `python tools/ext150_plugin_candidate_preview.py` | 成功。正常候補を生成。型不正、旧版、旧snapshot、未申告能力、重複JSONキー、直接書込フィールドを拒否 |
| `python -m unittest discover -s tests/unit -p test_ext150_plugin_candidate_preview.py -v` | 1件成功。原文保持、候補状態、承認なしを確認 |
| `python -m unittest discover -s tests/unit -p test_plugin_candidate.py -v` | 15件成功。参照、能力、重複、非有限値、承認分離の関連回帰 |

本番環境、外部 Plugin、商用配布、独立受入は未実施。承認済みリンク、EvidenceRun、正本への書込みなし。採用範囲と権限の決定は親 #107 のレビュー対象。
