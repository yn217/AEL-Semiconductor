# AI タスク結果の人間レビュー

実行台帳の「AI結果の人間レビュー」は、構造検証を通過して確定した結果を対象とします。結果キーを入力して根拠と版を取得し、担当・理由を入力して判断をプレビュー、記録します。結果の確定と人間承認は別の操作です。

ローカルの `.sael/human-review-policy.json` に明示した方針を使用します。既存の `actors`、`families`、`targetAuthors` に次の情報を設定してください。設定ファイルはコミットしません。

```json
{
  "revision": "local-1",
  "actors": {"reviewer": ["RESULT_REVIEWER"]},
  "families": {
    "AI_RESULT": {
      "kind": "REV-H001",
      "roles": ["RESULT_REVIEWER"],
      "evidence": ["VALIDATED_RESULT", "SOURCE_REFS"],
      "decisions": 1
    }
  },
  "targetAuthors": {"TARGET-ID": "author"}
}
```

これは設定例です。レビュー種別と権限はプロジェクトの承認方針に合わせて選択します。`TARGET-ID` は根拠取得結果の `target` です。既存の方針に追加し、作成者を確認して登録します。作成者自身の承認は許可されません。方針や対象結果が変わると旧判断は現行の承認に数えません。

計画終了プレビューは承認数と処理数を別に集計します。未承認、未処理、未解決タスクがある場合や方針がない場合は終了可能と表示しません。終了操作には `actors` の `PLAN_CLOSER` 権限、担当、理由が必要です。終了確認時に条件を再検査し、明示操作で対象 shard の計画を終了します。
