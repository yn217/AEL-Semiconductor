# AIタスク計画 Workbench

SEC-009 の計画は原文台帳、識別台帳、構造 manifest を読み、主原文と補助文脈を区別します。
共通観点と確認済み IP 帰属を使い、義務を shard 単位で割り当てます。
未取得の原文、図、未解決参照は未処理のまま blocked にします。

```powershell
python -m planner_workbench --scope-db .sael/coverage/source.sqlite3 --identity-db .sael/coverage/identity.sqlite3 --structures .sael/coverage/manifests --ip-manifest .sael/coverage/ip-scopes.json --common-results .sael/coverage/perspectives.sqlite3 --ip-results .sael/coverage/ip-perspectives.sqlite3 --scope scope-1 --output .sael/coverage/plans.sqlite3
```

上記は計画の概要を表示します。保存・中断後の再開には `--write` を指定します。
入力が変わった場合は別の出力先を使用してください。Workbench は
`.sael/coverage/plans.sqlite3` を表示します。分割・統合は同一 shard 内で差分と予算を確認して保存します。
元の shard は履歴に保存します。計画作成は AI 実行や処理完了を意味しません。

`--policy`、`--model`、`--passes` は JSON ファイルを指定できます。
モデル能力が不明なら保守的な上限を使用します。複数の独立 pass を指定した場合、
既存結果に pass 別証跡がないため再確認が必要です。
