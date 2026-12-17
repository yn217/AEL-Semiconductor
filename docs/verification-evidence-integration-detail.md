# 検証環境・証跡 横断実装契約 v0.23
55〜66の詳細設計を09/19/24/20/11に接続する。既存schema v1とMVP範囲を変更しない。拡張機能はM3以降のレビュー案。
## 1. 正本と観測
Requirement→Acceptance→Obligation→Pattern→Checkpoint→Trace/EvidenceRunを維持。UVM階層、SVA attempt、coverage report、formal proof、波形、scoreboard結果は追加の観測データであり、要求正本や承認を代替しない。checkpoint状態は09のpass/fail/not_run/inconclusive/blocked。鮮度、DEMO、適用性、実行状態を直交属性とする。
## 2. Import pipeline
manifest→安全path/hash検査→tool/version/capability→正規化→snapshot/profile/compile照合→checkpoint根拠解決→冪等保存→集計。runId同一でdigest相違なら競合。未対応項目の原本参照と診断を保持。入力失敗を0/PASSにしない。派生索引は再構築可能とし原本・承認履歴を保持。
## 3. 集約
09/24の計画・実装・評価・合格を独立計算。必須checkpointのfailあり→fail、全pass→pass、それ以外incomplete、全承認済みNA→NA。現行証跡のみ判定対象。旧版FAILも履歴から閲覧可能。Functional/Code CoverageとAssertion、Formalの結果は別metric。異runの組合せは事前承認済みポリシーを要求。
## 4. 拡張API候補
GET /api/v1/verification-runs/{id}/components
GET /api/v1/verification-runs/{id}/coverage
GET /api/v1/verification-runs/{id}/assertions
GET /api/v1/verification-runs/{id}/proofs
GET /api/v1/verification-runs/{id}/wave-events
GET /api/v1/verification-runs/{id}/failures
GET /api/v1/signoff-gates
全取得はsnapshot/profileと対象scopeを明示。波形はsignalRefs、整数tick範囲、cursor/limitを持つ。未対応/未計測と空結果を区別。正式OpenAPI、DB migration、外部runner権限は別レビュー。書込は既存Review/draft規約。
## 5. 評価
詳細受入72項目と固定期待値10件を登録。正常対照・故障注入・独立oracle・実runner・実ブラウザ操作は別途必要。正式tool仕様への対応可否はadapter選定時に検証する。