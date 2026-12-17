# 80 AI仕様書レビュー v0.15

## 1. 範囲
P0。14/24/26/35/36を補完。M2手動、M3決定論的探索、M4 AIを維持。既存MVPを拡張しない。

## 2. 機能要求
条件重複、未定義、矛盾、優先順位、保持、副作用、reset、境界、単位、時点、構成を独立観点に分解。一般規則から導出可能な期待と真の欠落候補を区別。

## 3. 処理契約
観点×SourceUnitのレビューキューを永続化。指摘に原文span、反例条件、根拠、反証を保存。36のGapRecord候補へ。
Task/WorkItemの既存契約を再利用。入力snapshot/profile、対象キー、入力digest、モデル・prompt版、試行、出力参照、診断を保存。候補と承認、処理完了と要求充足を分離。

## 4. Workbench
対象一覧、未処理、候補、blocked、failed、staleを表示。原文と候補を左右比較し、根拠へジャンプ。予算停止はpartial。承認なしに正本変更しない。

## 5. 受入
- AI-80-01: Full同時read/write規則の削除を検出し、正常版に同じ欠落を誤報しない。
- AI-80-02: 中断・再開で対象消失なし。
- AI-80-03: 根拠不存在・版不一致を拒否。
- AI-80-04: AI候補を自動承認しない。

## 6. 未決事項
正式schema/API、adapter、実fixture、評価測定は未実施。初稿。

## 7. 独立レビュー詳細（v0.20）
### 7.1 レビュー対象と観点
ReviewPlan {id,snapshotId,profileId,sourceUnitRefs,requirementRefs,caseRefs,ruleSetVersion,scopeDigest}。ReviewTargetKeyは対象ID×ruleId×profile×case/expectation（適用時）。Coreがキーを発行しモデルに全件探索を委任しない。
26のSR-01〜12を維持し、補助観点として条件の全域/排他、明示優先、保持、複数更新、順序/overlap、資源同一性、reset/error介入、構成端点、時間/観測を登録する。各観点は適用性、必要資料、検査方法（deterministic/model/human）、完了条件を持つ。観点ライブラリ改版で旧判定を再利用しない。
### 7.2 出力
FindingCandidate {targetKey,ruleId,classification,affectedRefs,sourceAnchorRefs,searchScope,missingUnits[],counterexample?,rationale,alternativeInterpretations[],proposedDisposition}。classification=missing_candidate/conflict_candidate/ambiguous/incomplete_search/no_finding_candidate/not_applicable_candidate。反例にはpre条件、動作、時点、期待の相違、根拠を保持。未取得がある場合はincomplete_searchを優先し、設計者の確認まで欠落を断定しない。
### 7.3 二段レビュー
A担当は原文から期待と不足を抽出。B担当はAの結論・自己評価を受けず、同じ対象と許可資料から独立判断。統合担当が両結果の和集合を取り、同一診断候補を束ねる。片側だけの指摘も消さない。機械検査のSAT/型診断は別根拠として提示。反証に失敗しても自動却下せずhuman reviewへ。AI自身の修正でレビュー合格を作らない。
### 7.4 受入追加
SR-D01 正常Full同時動作を欠落と誤報しない。SR-D02 一般規則も除いた隔離fixtureで欠落候補。SR-D03 規則矛盾と単なる重複を区別。SR-D04 検索不足でno_findingを確定しない。SR-D05 一方のみの指摘保持。SR-D06 BにA結論を渡さないことをmanifestで確認。
