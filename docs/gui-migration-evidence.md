# GUI 移行評価 manifest の追加項目

GUI 受入・移行 Workbench の評価では `dataPreview` と `rollbackPlans` を使用する。
`dataPreview.before` と `dataPreview.after` は ID を持つレコード配列とする。
各レコードの `sourceDigest`、`references`、`approvalHistory`、`evidence`、`expectedSet`
および未知フィールドを保持する。欠落や変更は隔離対象として報告する。

`rollbackPlans` は計画の配列とする。各計画には `layers`、
`targetCanReadCurrentSchema`、`preservationTestDigest`、`stopConditions`、
`recoveryProcedure` を指定する。`schema-data` を含む計画には
`backupDigest` と `restoreTestDigest` も必要となる。計画全体で
`ui-flag`、`frontend`、`api`、`schema-data` をカバーする。

評価は証跡の構造とレコード保持を確認する。ダイジェストの実体、復元試験、
権限、独立レビューは別途確認する。評価結果は移行や Rollback を実行しない。

`schema-data` の計画には `backupId` も指定する。`backupDigest` は
Workbench のバックアップ復元プレビューが返す `previewDigest` と一致させる。
評価時にバックアップの所属とファイルハッシュを再確認する。
`restoreTestDigest` の実体と復元試験結果は独立レビューが必要となる。

隔離復元はコピー後に SQLite の integrity_check を実行し、receipt.json を保存する。
戻り値の `restoreId` と `restoreDigest` を計画の `restoreId` と
`restoreTestDigest` に設定する。評価時に receipt、復元ファイル、元バックアップの
ハッシュとスコープを照合する。正本への適用や運用上の復旧試験は別途承認が必要となる。

評価時には `.sael/coverage/*.sqlite3` の現行ストア全体を確認する。人間レビューと GUI 受入記録のストアも対象となる。複数の計画に分けてバックアップできる。未収録のストアは `missingSources` として報告し、隔離復元が確認できるまで評価を停止する。
