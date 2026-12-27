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
原文テキストや画像の根拠を確認できない要素は未処理として残ります。

## 画像根拠の照合

構造分解で画像ハッシュを取得できた FIGURE は、Source ID 台帳に画像ハッシュを保持します。
結果の `sourceEvidence` に `imageHash`、対象の `occurrenceId` を使った `locatorRef`、
台帳と一致する `locator` を指定すると、画像と位置を照合できます。
PDF の位置未確定画像やハッシュ未取得画像は受理しません。
この照合は画像の同一性と位置を確認するもので、画像の意味解釈はレビュー対象です。
旧台帳に画像情報がない場合は、原文を再分解して新しい manifest を登録してください。

## 再投入

セルの詳細から確認者と理由を入力して再投入待ちを登録できます。既存の回答と承認履歴は保持されます。
AI タスク計画の再生成時に `--common-results .sael/coverage/perspectives.sqlite3` を指定すると、
待機中の義務が再び計画対象になります。旧計画は再投入集合が変わると旧版表示になります。
新しい結果には前回より大きい `attempt` を明示してください。登録後に待機状態が解消されます。
再投入登録は外部 AI の実行を開始しません。

