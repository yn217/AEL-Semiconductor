# SEC 受入証跡の照合

SEC-AUDIT-01〜05 の静的参照と実行結果を分けて確認します。各観察項目は `src/sael/analysis/sec_acceptance_audit.py` の `CHECKS` に対応します。選択した試験は受入全体の代替にはなりません。

```powershell
python -B -m sael.analysis.sec_acceptance_audit --requirement SEC-012
python -B -m sael.analysis.sec_acceptance_audit --requirement SEC-012 --run
python -B -m sael.analysis.sec_acceptance_audit --recorded
```

`--run` は一つの要求に対応する明示的な試験だけを実行します。JSON の `evidenceState` は未実行、欠落参照、成功、失敗、版変化を区別します。実行前後の fingerprint、環境、再実行可能なコマンド、試験件数を記録します。版が変わった場合は成功結果も現行の証跡として扱いません。

`acceptance` は独立した受入審査が済むまで `unverified` を保持します。`outstanding` は実仕様、独立審査、負荷測定など、対象試験で確認できない事項です。外部モデル実行やブラウザ操作は行いません。

保存した代表要求の実行結果は `evidence/core/sec-audit-01-05-focused.json` にあります。`--recorded` は現在の fingerprint と比較し、変更後の結果を `stale` と表示します。未実行要求の成功を推定しません。現行版を再確認する場合は該当要求を `--run` で指定します。

後続監査は `run_audit(checks_by_requirement, outstanding, requirement, execute)` を利用できます。試験指定は `test_module:Class.test_method` 形式で、`tests/unit` の明示的なメソッドを使用します。
