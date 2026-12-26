# SEC-027 再投入ワークベンチ

AIタスク計画で元タスクの実行台帳を読み込み、担当と理由を入力する。SEC-027 でポリシー JSON を試算・保存し、別担当で承認する。承認済みポリシーと現行の SEC-026 評価を指定して再投入を試算する。

```json
{
  "policyId": "approved-policy-id",
  "evaluationId": "current-evaluation-id",
  "gateId": "GATE-007",
  "snapshotId": "coverage-snapshot-id",
  "axis": "PROCESSED",
  "offset": 0,
  "reasonCodes": ["RTY-001"]
}
```

ゲートが依存待ちなら上流を先に処理する。原文と選択タスクの一意な対応だけを計画に含め、対応不能な義務は `unmapped` に残す。offset を進めて続きを確認できる。承認残件は `APPROVED` 軸で分離する。追加原文は `extraContext` に occurrence ID を指定する。必須文脈と予算を検査する。

保存後に待機キューから取得し、同じ担当で手動引継ぎを取得する。返却 JSONL を操作 JSON の `raw` に入れ、`jobId`、`inputDigest`、`attempt`、`generation` とともに結果検査へ渡す。部分成功後は待機解除して残件のみ再取得する。世代と期限を照合し、構造検査済み結果を SEC-011 の台帳へ保存する。停止、復旧、取消と失敗理由を履歴に残す。

ポリシーには試行上限、戦略上限、待機、並列数、優先度の経時加算、バッチサイズを保持する。別モデルは承認済み `allowedModels` に限定する。外部AIの自動起動と送信は行わない。機械検査、Solver、人間判断、差分レビューは専用画面に引き継ぐ。

現段階の結果は構造検査済みで意味承認は未完了。元の抽出台帳への結果反映、専用画面への自動引継ぎ、全原因に対する自動分割、認証基盤による担当権限確認は未接続。SEC-026 はこの台帳の VALIDATED をゲート PASS とみなさない。実ブラウザ操作は未検証。

対象検証は `python -B -m unittest discover -s tests -p test_retry_workbench.py` と `node --check viewer/services/planner-workbench.mjs`。
