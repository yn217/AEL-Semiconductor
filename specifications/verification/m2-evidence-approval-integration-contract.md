# v0.98 M2 検証結果・証跡・承認統合契約

状態: 正式化候補。09/19/24/55–66、v0.23、v0.30、v0.93–97を接続する。現行Schema/API/DDLは変更しない。M2は手動登録・比較・有限組合せ評価、EDA自動連携・solver・AI自動判断は後続段階。以下の型は派生表示の候補であり正本への追加ではない。

## 1. 判定軸
|軸|根拠|禁止する推論|
|---|---|---|
|仕様定義|CaseEvaluation.specificationState、原文|RTLの動作から仕様確定|
|適用性・到達性・刺激合法性|有効CaseAssessment|禁止刺激を一律NA|
|計画充足|義務と承認済みPattern/Checkpoint|パタン件数で網羅性確定|
|実装リンク|role付きTrace、型付きanchor|リンク存在から機能PASS|
|実行結果|EvidenceRun.results|exit 0からPASS|
|鮮度・信頼性|入力digest、artifact、scope、provenance|旧結果・syntheticを現行実績へ|
|人の承認|Review、Waiver|lifecycleやAI回答で承認代替|
|探索進捗|永続run/item/attempt|completedから検証完了|

## 2. 同一性と正本境界
評価対象は project/snapshot/profile/instance/obligation/pattern/checkpoint の組。checkpointId単独でjoinしない。既存EvidenceRunはrunId、profileId、tool、inputsの6 digest（spec/rtl/test/trace/profile/command）、seed、時刻、provenance、artifacts、resultsを持つ。結果はpatternIdとcheckpointIdで解決する。instanceやsnapshotを一意に復元できない既存証跡は曖昧として保持し、勝手に全instanceへ展開しない。新規必須fieldは正式移行時に審査する。
ReviewはtargetId/targetDigest/profileDigest/decision/previousReviewIdを持つ。WaiverはruleId/targetId/targetDigest/profileId/expiresAtを持つ。CaseAssessment/GapActionの候補をこれらの代用にしない。旧型のdigestとCOMB-DIGEST-1の目的別digestは無断で同一視しない。
派生 EvidenceProjection は scopeKey、runRef、resultRef、rawStatus、freshness、integrity、eligibility、reasonCodes、sourceRefs を持つ候補。正本に書き戻さない。

## 3. 取り込み・照合
1. v0.94共通受付でactor/action/requestDigestを固定。既存runIdとmanifest digest一致は冪等、不一致は競合。再送で別runを作らない。
2. schema検査、artifactのpath/hash/span、重複(patternId,checkpointId)、参照型、profile、対象instanceの一意性を検査。重複結果は暗黙のlast-wins禁止。
3. 6入力digest、実行manifest、checker版、期待値、刺激、観測時点、tool条件を照合。必須情報が取得不能ならunknown。入力が明確に異なればstale。破損はintegrity errorとして保持。
4. provenance=syntheticはDEMO専用。importedは自動的にreal相当とせず、出所と実行根拠の確認を要求。実行済みでも観測不能、assertion vacuous、attempt 0、drain未確認等は必要checkpointをPASSにしない。
5. stagingから検査済み正本を公開。派生集計は同一snapshot世代で再構築。索引失敗はindex_pending。公開後の応答断は元受付結果を復元し再適用しない。

## 4. 集約規則
09のcheckpoint status（pass/fail/not_run/inconclusive/blocked）を保持する。stale/unknown/DEMOは別軸でありstatusの上書き禁止。
対象checkpoint集合を固定し、承認済みNAのみ適用分母から除外する。Waiverによるリスク受容はNAやPASSに変換しない。適用性不明は除外しない。
現行の適格な必須checkpointにFAILがあればパタンFAIL。全適用必須checkpointがPASSかつ集合完全ならPASS。それ以外incomplete。非空の全checkpointが承認済みNAならNA。空集合はincomplete、0/0の率はN/A。分母未確定は率unknown。既知FAILは分母未確定でも隠さない。
複数run/seedの合成は事前承認済みの集約ポリシーが必要。既定は単一run。複数runの都合の良いPASSだけを拾わない。再試験によるFAIL解消は対象scope、原因、修正、再試験範囲を記録し、履歴FAILを消さない。競合する現行結果はFAIL優先の表示と競合診断、解消までsign-off不可。
計画・実装・実行・PASS率は別分母とし、coverage hit率を機能合格率へ混ぜない。集合の重複を排除し、分母と除外一覧を表示。

## 5. 承認・失効
Reviewの有効性はdecision=approved、権限、対象digest/profile一致、履歴head、対象lifecycle、参照解決を全て確認する。proposedは候補、rejectedは不承認。履歴分岐・循環・不明なheadは有効承認なし。最新時刻だけで選ばない。Waiverは対象・規則・profile・digest・権限・期限を照合し、評価時刻が期限以上なら失効。期限不明も無効。
仕様期待変更は評価と承認を再確認、checker変更は実行証跡を再照合、profile変更は対象範囲を再計算。位置のみ変更でも実行manifestは独立判定。未解決依存はunknown。AIの提案は承認操作を自動実行しない。
承認時は表示snapshot、対象digest、Review head、権限をCAS再確認。遅延回答は元版の候補として保持。公開後の変更で現行性を再計算し、旧承認を削除しない。

## 6. FIFO対照
DEPTH=8、Fullで同時read/write、仕様がread受理/write拒否を定める場合、CP-RD、CP-WR、CP-OCC（更新後7）、CP-PTR、CP-DATAを独立に扱う。CP-WRがPASSでもCP-OCC未観測ならパタンincomplete。CP-DATAのFAILは他のPASSで相殺しない。禁止writeの拒否確認は合法性評価と別の義務。旧DEPTHや別instanceの結果は現行へ転用しない。期待値は原文から確定し、RTL実測から逆生成しない。

## 7. Workbench
左右/上下/3ペインの仕様・RTL・検証パタン比較を維持。選択checkpointから原文、checker、ログspan、run条件、承認履歴へ双方向移動。下または右のAIドックは候補判断、根拠、反例、鮮度を表示し、実測列と分離。表の列は仕様状態/適用性/実装リンク/実行/鮮度/承認/除外理由。旧版表示には版ラベル。未実行・不明・失敗・NAを色だけで区別しない。分母クリックで対象一覧、除外理由、未確定範囲を開く。v0.96の異常時表示を適用し、再索引中の旧集計を現行と表示しない。

## 8. 受入候補
固定対照は tests/contracts/m2-evidence-approval-vectors.json。製品Core、実EDA、実ブラウザ、権限、複数DB公開、正式schema移行は未検証。追加受入: 旧10 kind往復、実ログ破損、同一checkpoint別instance、並行承認CAS、期限境界、再索引中の版固定、異run合成、実FIFO故障注入、UI分母一致、旧版履歴復元。次工程は全仕様の矛盾・不足確認（v0.99候補）。
