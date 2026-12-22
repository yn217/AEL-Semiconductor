# オフラインCLI診断の再現実行記録 (#21 / PRD-012 / AT-011, AT-025)

- 対象コミット: d28c61b（ブランチ issue/21）
- 環境: Windows 10 Home 10.0.19045 / Python 3.10.9 / 実行日 2026-12-22
- 実行者: 自動実装エージェント（独立レビューではない）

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
- 別OS（Linux）での実行はこの環境では未実施（CI定義は既存コミット 9df32d8 にあるが、結果は未確認）。
