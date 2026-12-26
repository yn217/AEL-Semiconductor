# 抽出観点 Workbench

SEC-005 の共通観点と原文カバレッジ範囲から、原文×観点の期待義務をページ単位で表示します。
結果未登録のセルは未処理です。セルを選択すると質問と登録済み証跡を確認できます。
処理率は要求抽出の Recall を表しません。

原文カバレッジ台帳を登録した後、検証済み結果をローカルで取り込めます。
結果 JSON は SEC-005 の結果オブジェクトの配列です。各結果に
`scopeId`、`occurrenceId`、`perspectiveId`、`perspectiveRevision`、
`inputDigest` を含めてください。入力 digest は識別台帳の
`occurrences.content_hash` です。引用は同台帳の原文と照合します。

```powershell
python -m perspective_workbench --scope-db .sael/coverage/source.sqlite3 --identity-db identity.sqlite3 --results-db .sael/coverage/perspectives.sqlite3 --scope scope-1 --results results.json
```

不明な義務、版不一致、無効な引用、同一試行の重複は取り込みを拒否します。
観点ライブラリを指定する場合は `--library` に版付き JSON を渡します。
画像など原文テキストがない要素はこの取り込みでは検証できず、未処理として残ります。
