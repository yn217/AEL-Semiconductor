# 85 AIエージェント分業 v0.15

## 1. 範囲
P0。14/24/26/35/36を補完。M2手動、M3決定論的探索、M4 AIを維持。既存MVPを拡張しない。

## 2. 機能要求
抽出、生成、反証、統合、機械検査を論理分離。反証担当は生成者の自己評価を初回に受け取らない。人のみ承認。

## 3. 処理契約
依存DAG、lease、冪等キー、retry上限、予算、取消、blockedを管理。独立タスク継続。正本書込と外部実行を禁止。
Task/WorkItemの既存契約を再利用。入力snapshot/profile、対象キー、入力digest、モデル・prompt版、試行、出力参照、診断を保存。候補と承認、処理完了と要求充足を分離。

## 4. Workbench
対象一覧、未処理、候補、blocked、failed、staleを表示。原文と候補を左右比較し、根拠へジャンプ。予算停止はpartial。承認なしに正本変更しない。

## 5. 受入
- AI-85-01: 1件blockedでも独立項目を継続。lease切れ再開で二重登録なし。
- AI-85-02: 中断・再開で対象消失なし。
- AI-85-03: 根拠不存在・版不一致を拒否。
- AI-85-04: AI候補を自動承認しない。

## 6. 未決事項
正式schema/API、adapter、実fixture、評価測定は未実施。初稿。

## 7. オーケストレーション詳細（v0.20）
### 7.1 役割・権限
|role|入力|出力|禁止|
|---|---|---|---|
|inventory|原文索引|SourceUnit台帳|資料の無断除外|
|author|根拠・章計画|要求draft|設計決定|
|linker|要求・IR|Trace候補|承認|
|planner|義務・case|Pattern候補|期待捏造|
|counter_reviewer|原文・対象のみ|独立指摘|初回生成結論参照|
|integrator|双方候補・機械診断|統合案|片側指摘の無断削除|
|validator|型・参照・版|決定論的診断|意味保証の偽装|
|human|候補・根拠|Review|既存権限に従う|
### 7.2 DAG・状態
35のWorkItemを再利用し、AgentTaskにrole,taskKind,targetKey,dependencies,contextManifestRef,attemptPolicy,budgetRefを追加。依存DAGを事前検査し循環を拒否。依存は成果物の有効性を条件とし、reviewedを要求する箇所は明示。生成と独立反証は同じ入力版で並行可能。統合は両方の結果または明示blocked診断を受け取る。
状態は35に従いqueued/running/proposed/needs_review/blocked/failed/canceled/stale/reviewed。14のneeds_inputはblocked reasonまたはneeds_review reasonへ正規化する案。状態変更はlease tokenとexpectedRevisionでCAS。attempt logはappend-only。
### 7.3 スケジューラ
ready=queuedかつ依存条件成立。priority→登録時刻→IDの安定順で選択し、長期待機はaging候補。worker数2、retry最大3、個別timeout120秒を初期設定候補とし、provider能力で調整。予算消費を予約してから呼び出し、残予算不足ならpartial。依存失敗は下流blocked、独立task継続。429等は上限付きbackoff、形式不正は修正再試行、根拠不足はneeds_input理由で停止。停止・再開でcursorと成果物を保持。モデルに任意shell/正本書込権限を与えない。
### 7.4 受入追加
ORCH-D01 DAG循環拒否。ORCH-D02 独立タスク継続。ORCH-D03 lease切れの後着拒否。ORCH-D04 retry上限でfailed残留。ORCH-D05 予算停止partial。ORCH-D06 反証context独立。ORCH-D07 人以外の承認拒否。ORCH-D08 版変更で旧task stale。
