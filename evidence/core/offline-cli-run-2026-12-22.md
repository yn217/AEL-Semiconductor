# オフラインCLI診断の再現実行記録 (#21 / PRD-012 / AT-011, AT-025)

- 対象コミット: d28c61b（ブランチ issue/21、初回実行時）／ 再実行: 3760f92（ブランチ gap/p、試験を追加したコミットの直前HEAD）
- 環境: Windows 10 Home 10.0.19045 / Python 3.10.9 / 実行日 2026-12-22（初回）、2026-12-24（再実行）
- 実行者: 自動実装エージェント（独立レビューではない）

## 再実行（2026-12-24, HEAD 3760f92 + 本コミットの試験追加）

- `python -m unittest discover -s tests -p test_offline_diagnostics_matrix.py` — Ran 3 tests, OK（新規: strict 非0と TRC-001 の断定）
- `python tests/test_offline_cli_reproducible.py` — Ran 2 tests, OK
- `python tools/regression_suite.py` — pass 18 / fail 1（`links`: docs の candidate 文書など既存のリンク切れ 31 件。本作業の対象外で未修正）
- 実行ログ（stdout/stderr のハッシュ、終了コード）の JSON 保存: 未達。`SAEL_OFFLINE_REPORT` 付きの実行がこの環境の権限で拒否されたため、成果物を生成していない。

## 再現手順

リポジトリ直下で実行する。

1. `python tests/test_offline_cli_reproducible.py`
   - examples/sync_fifo のコピー（clean と、仕様を改変した drifted）に対し、`check` / `check --strict` / `coverage` / `evidence inputs` を各2回、別プロセスで実行。
   - socket の connect・名前解決を全て失敗させ、試行があれば失敗とする。
   - stdout・stderr・終了コードが2回で完全一致、drifted の出力が clean と異なること、ソース非変更を確認。
2. `python tests/test_offline_diagnostics_matrix.py`
   - 未リンク入力で CLI check（2回、非ループバック接続拒否）が TRC-001 を出し、strict が非0で終了し、マトリクス（ブラウザ版・サーバ版）と一致することを確認。

## 結果

- 1: Ran 2 tests in 83.183s — OK
- 2: Ran 2 tests in 53.187s — OK

## 未達・制限

- 独立レビュー未実施。
- 実行ログ JSON（`SAEL_OFFLINE_REPORT` 指定）の生成は未達。必要なら `SAEL_OFFLINE_REPORT=evidence/core/offline-cli-report-2026-12-24.json python tests/test_offline_cli_reproducible.py` を実行する。
- #63 確認票は独立レビューと実ログ保存が残るため完了としない。
- 実ブラウザ確認はこの作業の対象外（未実施）。
- 別OS（Linux）での実行はこの環境では未実施（CI定義は既存コミット 9df32d8 にあるが、結果は未確認）。
