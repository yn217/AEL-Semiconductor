# REM-044 モデルadapter・送信許可・予算の実行記録

- 対象: Issue #88（REM-044）。基準コミット 0420043b に本記録と送信許可配線のコミットを加えた状態。
- 位置付け: 製品の一部の実装記録。独立受入、実プロバイダー通信試験、正式採用ではない。MVPの完了分母には含めない。

## 実行コマンドと結果

すべて Windows 上で `python -m unittest discover -s tests -p <ファイル名>` を実行した。

| 試験ファイル | 件数 | 結果 |
| --- | --- | --- |
| test_provider_example.py | 5 | OK |
| test_provider_load.py | 5 | OK |
| test_provider_redirect.py | 1 | OK |
| test_providers.py | 26 | OK |
| test_task_router.py | 46 | OK |
| test_external_send_default_off.py | 20 | OK（送信方針の配線試験2件を含む） |
| test_serve_launch.py | 4 | OK |

監査で報告された test_provider_*.py の失敗4件は、この基準コミットでは再現しなかった。tests/unit/test_provider_example.py の propose_checkpoint_links と review_change_impact の小・大文脈も queued 扱いで通る。

## 入出力

- 入力: examples/sync_fifo の固定データ、provider 設定（テストではテスト用 adapter と偽の送信関数）、送信方針（`SendPolicy`）、AI作業ポリシー。
- 出力: 上表の試験結果。送信が行われた場合の証跡は送信記録（`send_logger`）へ出力される。

## 実装した範囲

- `SAEL_SEND_POLICY` 環境変数で送信方針 JSON を読み込み、`serve.run` の `send_policy` 引数として Workbench サーバーに渡す。
- タスク実行で作る provider adapter ごとに、送信方針を設定し、送信直前の強制（`enforce_send_policy`）を常に有効にする。方針が無い場合は送信を拒否する（`no-policy`）。
- 試験: 許可された artifact の送信は通る、方針が無い送信は拒否されてネットワークに触れない。

## 未達・未対応範囲

- タスク全体の費用予算（金額上限、モデル単価、使用量の取得）は未実装。単価・通貨・上限の定義は仕様に無く、推測で作らない。
- 入力トークン上限は未実装。仕様は token 数の推定を使わないと定めており、送信前の上限は byte 基準のみ。
- 実プロバイダーとの通信試験は未実施（試験はすべてモックまたは偽の送信関数）。
- `SAEL_SEND_POLICY` の環境変数読込を通した起動試験は未実施（`serve.run` をモック化した試験のみ）。
- 独立レビュー、別OS、実ブラウザ確認は未実施。
- tests/security/test_security_confidentiality_acceptance.py:433 の expectedFailure（SEC項目の独立オラクル）は本件の範囲外のため未変更。
