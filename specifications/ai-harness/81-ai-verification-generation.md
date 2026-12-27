# 81 AI検証項目生成 v0.15

## 1. 範囲
P0。14/24/26/35/36を補完。M2手動、M3決定論的探索、M4 AIを維持。既存MVPを拡張しない。

## 2. 機能要求
09の義務と35の探索ケースを入力に、刺激・期待・観測・checker・時点を候補生成。17観点ID（16表示分類、CDC/RDC別）を適用性付きで展開。件数上限を完了条件にしない。

## 3. 処理契約
対象キー単位で生成、型検査、根拠検査、重複候補判定、独立反証。未処理cursorと失敗を保存し再開。
Task/WorkItemの既存契約を再利用。入力snapshot/profile、対象キー、入力digest、モデル・prompt版、試行、出力参照、診断を保存。候補と承認、処理完了と要求充足を分離。

## 4. Workbench
対象一覧、未処理、候補、blocked、failed、staleを表示。原文と候補を左右比較し、根拠へジャンプ。予算停止はpartial。承認なしに正本変更しない。

## 5. 受入
- AI-81-01: 120義務のうち50件でモデル停止しても残70件を維持。期待不明はTBD、刺激のみは未完。
- AI-81-02: 中断・再開で対象消失なし。
- AI-81-03: 根拠不存在・版不一致を拒否。
- AI-81-04: AI候補を自動承認しない。

## 6. 未決事項
正式schema/API、adapter、実fixture、評価測定は未実施。初稿。

## 7. 検証項目生成詳細（v0.20）
### 7.1 対象分割
Coreは09のleaf Requirement→Acceptance→Obligationと35の探索Case/Expectationを結合。対象キーはobligationId, profileId, caseId?, expectationId?, viewpointVersion。obligation未登録のケースは別の義務提案タスク。同じ意味の既存義務は82で統合候補とし無断増殖させない。
各対象で適用性を確認し、対象外候補、仕様未決、生成可能、資料不足を区別。条件分割は正常、端点、禁止刺激、保持、同時、時間、reset、error、構成等を17観点IDの適用範囲で展開。
### 7.2 入出力契約
GenerationRequest {targetKey, requirementRefs, obligationRefs, caseRef?, expectationRefs, approvedSpecAnchors, contextManifestRef, existingPatternRefs, methodCandidates}。
PatternCandidateは09/19のVerificationPattern形を再利用し、preconditions, stimulus, expected, observables, obligationRefs, profiles, method, limitationsを必須検査。候補ごとにsourceAnchorRefs、expectedOrigin=approved_spec/derived_candidate/TBD、detectionRationale（どの異常を検出するか）を付加する。RTLは観測点やchecker探索の参考であり、期待値の正本ではない。TBDは実行可能な期待として登録しない。
### 7.3 永続処理
1. 対象キー全件を登録（遅延列挙可能）。2. 予算内のbatchを取得（初期上限5対象/呼出の提案）。3. 応答を対象キー別に照合。4. 形式・根拠・時点・観測点・参照を検査。5. 82の重複/包含候補を検査。6. 独立担当が副作用・保持・条件反転を確認。7. 人レビュー待ちに登録。
モデルが一部だけ返した場合、有効な対象のみcommitし、欠落キーはqueuedまたはneeds_inputへ。空返答を対象完了にしない。拒否や失敗は理由付きで再試行。上限超過はblocked/failedを残す。旧snapshot応答を現行に採用しない。
生成件数、対象処理済み数、候補妥当数、人承認数、義務充足数は別集計。120対象で50候補があっても対象キーが40なら未処理80。50対象に有効判定がある場合のみ残70。
### 7.4 Workbench
対象別一覧で観点、前提、刺激、期待、時点、観測、根拠、重複、未処理理由を表示。左に仕様、右に生成パタン、下部に反証。フィルタと選択を保持したまま次の未処理へ移動。
### 7.5 受入追加
GEN-D01 120対象の50件停止で70残。GEN-D02 50候補/40対象なら80残。GEN-D03 5対象要求に3対象応答で2件再キュー。GEN-D04 刺激のみのパタンを拒否。GEN-D05 TBDを期待値に捏造しない。GEN-D06 Full時pointer保持とoccupancy更新を別checkpoint。GEN-D07 重複候補でも元義務を消さない。GEN-D08 古い応答を拒否。

## v0.31 検証義務抽出・網羅性台帳
[詳細仕様](../verification/verification-obligation-discovery-contract.md)。 原文棚卸し、17観点ID、条件分割、永続キュー、独立レビュー、分母と完了ゲートを定義。候補契約、正式統合・試験未済。
