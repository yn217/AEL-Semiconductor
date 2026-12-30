# GUI-030 作業ナビの表示切替

「ファイル → プロジェクト → 作業ナビの表示」で、作業ナビを表示する方式と
標準比較を切り替えられる。標準比較に戻すと作業ナビの入口だけを隠す。
要求選択、仕様・RTL・検証の比較操作、保存済みの作業記録は引き続き利用できる。
再び作業ナビを表示すると既存の記録を利用する。切替はデータの変換や承認を行わない。

設定はブラウザの localStorage にプロジェクトとプロファイルごとに保存する。
未設定時は従来の表示を維持する。他のタブには再読み込み後に反映される。
保存できない場合は変更を適用せず、画面に通知する。

これは利用者ごとの表示切替と復元の経路である。組織全体の段階展開や
データ移行の承認は行わない。展開判断には既存の
`gui_migration_ledger.evaluate_flag_rollout` と `evaluate_rollback` の証跡評価、
互換性確認および独立レビューを別途使用する。

受入 manifest の `featureFlags` に作業単位の `workId`、`dependencyIds`、`audience`、
`schemaCompatibility`、`expiresAt`、`evidenceDigest` と状態保全の確認項目を指定する。
依存先の欠落、循環、対象利用者・スキーマの不一致、期限切れをブロックする。
切替を使わない場合は空配列と `flagsNotRequiredReason` を指定する。
評価結果は独立レビュー待ちとなり、表示設定や永続データを自動変更しない。

限定確認は `node tests/gui_migration_mode.test.mjs` と
`python -B -m unittest discover -s tests/unit -p test_gui_migration_ledger.py`。
実ブラウザでの切替確認は未実施。
