# 原子要求レビュー

SEC-007 の分解候補は、原文カバレッジ範囲と識別台帳の原文に照合して登録します。
入力 spec は `groupId`、`scope`、`sources`、`children` を持つ JSON です。
`sources` の各要素には `occurrenceId`、`locatorRef`、`text`、`start` を指定します。
`start` は原文要素内の文字オフセットです。子の `sourceEvidence` は同じ ID と locatorRef、
引用 `quote` を持ちます。重複する引用には `startChar` を指定します。
関係、時間、型、未確定項目は `requirement_atoms.py` の候補契約を参照してください。

```powershell
python -m atomic_workbench import --scope-db .sael/coverage/source.sqlite3 --identity-db identity.sqlite3 --spec decomposition.json --db .sael/coverage/atoms.sqlite3 --scope scope-1 --actor reviewer --perspective-version perspective-revision
```

Workbench の「原子要求レビュー」で原文と子義務を比較できます。編集では差分と構造検査を
プレビューしてから新しい run を保存します。旧 run と承認履歴は保持し、変更された run は
旧版として扱います。未解決の構造指摘がある run は承認できません。
形式等価性はモデル化した論理式の範囲に限られます。
