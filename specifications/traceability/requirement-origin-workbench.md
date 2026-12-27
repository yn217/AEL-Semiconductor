# 要求出自レビュー

SEC-008 の候補と診断を別レコードとして管理します。原子要求 run と原文範囲の版に
根拠を結び付け、承認、出自、公開状態を独立して表示します。
原文の直接規定や形式式への変換はレビュー担当者の確認が必要です。

```powershell
python -m origin_workbench --project . --snapshot SNAP-001 --profile default --scope scope-1 --run 1 --kind candidate --input candidate.json --actor reviewer --reason "原文照合"
```

候補は `candidateId`、`origin`、`statement`、`scope`、`sourceEvidence` を持ちます。
`scope.revisionId` は snapshot ID、引用の `revisionId` は文書の版 ID を指定します。
導出には承認済み前提、論理式、導出式が必要です。検査は有界の命題論理を対象とし、
時刻、型、X/Z などの未形式化部分を証明したことにはなりません。

Workbench の「要求出自」で候補登録、根拠比較、承認・保留・却下、診断遷移を行えます。
仕様漏れ確定には探索範囲確認が必要です。登録可能の表示は既存要求への正式公開を意味しません。
正式要求の登録は既存の要求登録手順で別途行います。
