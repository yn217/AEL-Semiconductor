# SEC-029 要求抽出の評価

AIタスク計画の SEC-029 でローカル正解データ、抽出 run、対応裁定を順に登録し、それぞれ別担当が審査する。採点は承認済みの版と原本ハッシュに固定する。外部モデルの呼出しや正解の送信は行わない。

正解データの入力例

```json
{
  "revision": "gold-1",
  "partition": "DEV",
  "documents": [{"id":"doc-1","seriesId":"series-1","path":"spec.md","sha256":"実際のSHA256"}],
  "atoms": [{"id":"g1","documentId":"doc-1","severity":"HIGH","features":{"action":"hold"},"evidence":["loc-1"]}]
}
```

文書系列を DEV、TUNE、HOLDOUT に重複登録できない。run は `datasetId`、`rawPath`、`status`、`repetition`、`budgetMode`、`budget`、構成情報を指定する。raw JSON は `predictions` 配列に ID、features、evidence を持つ。構成の必須項目は variant、modelProfile、promptRevision、skillRevision、segmentation、contextPolicy、passPolicy、retryPolicy、harnessRevision。

対応裁定は `datasetId`、`runId`、`groups` を指定する。各 group は goldIds、predictionIds、verdict、evidence を持ち、1対多と多対多を扱う。verdict は FULL、PARTIAL、NO、UNKNOWN。未対応を確定する場合は unmatchedGold と unmatchedPredictions に ID を列挙する。未裁定は未知として上下限に残る。指標別判断は judgments、構造完了率は同じ原本に対応する coverageSnapshot を指定する。

採点結果は reportId で保存する。比較には reportIds を指定する。同じ正解版・評価器・予算条件を要求し、失敗 run 数、重大欠落、文書単位の対応差を表示する。5文書以上で文書単位 bootstrap 区間を計算する。

意味対応は独立審査を要求する。類似候補は正解判定に使用しない。未知の実製品要求の絶対 Recall は保証しない。自動モデル実行、型付き意味等価性の自動裁定、組織認証、実ブラウザ操作は未接続・未検証。

対象検証は `python -B -m unittest discover -s tests -p test_evaluation_workbench.py` と `node --check viewer/services/planner-workbench.mjs`。
