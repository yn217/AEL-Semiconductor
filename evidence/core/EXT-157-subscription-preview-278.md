# #278 EXT-157 サブスクリプション経路

#43 / #186 の既存 `src/sael/core/subscription_status.py` を再利用する。固定偽接続の読み取り専用 fixture であり、認証・接続・送信は実行しない。

## 再現

Windows、Python 3.10.9。入力は fake-cli の固定 probe report。

| コマンド | 結果 |
| --- | --- |
| `python tools/ext157_subscription_preview.py` | 成功。利用可能、未接続、利用条件外、未対応方式 blocked、有料 fallback blocked を確認 |
| `python -m unittest discover -s tests/unit -p test_ext157_subscription_preview.py -v` | 1件成功。全経路 sent=false、billing=none |
| `python -m unittest discover -s tests/unit -p test_subscription_status.py -v` | 7件成功。認証情報拒否、不正型、APIキー不要の手動取込を含む |

実契約・CLI 認証の確認、外部送信、課金、セッション流用、独立受入は未実施。対象方式と権限の決定は親 #108 のレビュー対象。
