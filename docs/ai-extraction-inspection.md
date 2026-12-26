# AI 抽出のローカル検査

SEC-009〜018 の既存実装を対象に、読み取り専用で検査します。SEC-AUDIT-03/04 の調査にも利用できます。
外部 AI の起動、台帳への登録、承認は行いません。

```powershell
python -m tools.inspect_ai_extraction audit --first 9 --last 13
python -m tools.inspect_ai_extraction audit --first 14 --last 18
python -m tools.inspect_ai_extraction task-manifest --root . --snapshot $snapshot --profile $profile --task $task --attempt $attempt
python -m tools.inspect_ai_extraction output --manifest manifest.json --raw result.jsonl
python -m tools.inspect_ai_extraction output --manifest structured-manifest.json --raw result.jsonl --structured
python -m tools.inspect_ai_extraction review-input --bundle input.json
python -m tools.inspect_ai_extraction review --bundle review.json
python -m tools.inspect_ai_extraction compare --bundle compare.json
```

標準出力は JSON です。監査は指定範囲のソースと名前が一致する試験ファイルの直接 import を調べます。試験は実行せず、受入合格を意味しません。
入力は各 2 MiB までです。出力や入力に仕様原文が含まれる場合は、共有先を確認してください。

`task-manifest` は現在の計画に対する検査用 manifest を生成します。指定した attempt のリース所有権は検証しません。登録には既存の Workbench を使用してください。
`review-input` は obligation、source、任意の context、requirements、prior、excludedTexts を持つ JSON を受け取ります。独立レビューの実行環境の隔離は別途確認してください。
`review` は obligations、result、inputDigests、sourceEvidenceIds を受け取ります。
`compare` は left、rights、任意の assumptions を受け取ります。各候補は id、guard、action を持ちます。
構造検査や限定された論理式の比較は、原文の意味的な網羅性や人間の承認を保証しません。
