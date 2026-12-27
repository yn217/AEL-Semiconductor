# 83 仕様網羅性の評価 v0.15

## 1. 範囲
P0。14/24/26/35/36を補完。M2手動、M3決定論的探索、M4 AIを維持。既存MVPを拡張しない。

## 2. 機能要求
原文処理、要求、条件、動作、組合せ、状態、時間、構成、資源、例外、観測の分母を別管理。未承認分母・未探索範囲を明示。

## 3. 処理契約
35の列挙・評価・レビュー完了を独立集計。分母unknownは率なし。優先順位による未探索を除外扱いしない。
Task/WorkItemの既存契約を再利用。入力snapshot/profile、対象キー、入力digest、モデル・prompt版、試行、出力参照、診断を保存。候補と承認、処理完了と要求充足を分離。

## 4. Workbench
対象一覧、未処理、候補、blocked、failed、staleを表示。原文と候補を左右比較し、根拠へジャンプ。予算停止はpartial。承認なしに正本変更しない。

## 5. 受入
- AI-83-01: 全既知義務処理済みでも未解析図注があれば仕様完全としない。
- AI-83-02: 中断・再開で対象消失なし。
- AI-83-03: 根拠不存在・版不一致を拒否。
- AI-83-04: AI候補を自動承認しない。

## 6. 未決事項
正式schema/API、adapter、実fixture、評価測定は未実施。初稿。

## 7. 網羅性指標・完了ゲート詳細（v0.20）
### 7.1 分母
CoverageScope {id,snapshotId,profileId,catalogDigest,partitionDigest,ruleSetDigest,bounds,approvalState}。各dimensionにexpectedCount（10進文字列/null）、enumeratedCount,evaluatedCount,reviewedCount,excludedCount,unknownCount,blockedCount,failedCountを持つ。異scopeの数値を合算しない。
|dimension|対象単位|
|---|---|
|source|章/段落/表セル/図注/脚注|
|requirement|leaf要求と受入条件|
|condition|axis partitionとcase output|
|operation|operation/phase|
|interaction|関係、資源、transaction、時間上限付きcase|
|state/time|状態遷移、時点、遅延区間|
|configuration|profileと合法構成|
|exception|reset/error/禁止刺激の期待|
|observation|checkpointと観測・checker|
### 7.2 計算・ゲート
承認済み除外を除いた既知対象のみ分母に用いる。未承認除外候補は分母に残す。分母nullまたは0ならrate=nullと理由。列挙率=登録済み一意対象/計画対象、評価率=有効評価済み対象/適用対象、レビュー率=必要承認済み/適用対象。unknown/blocked/failedは評価完了に数えない。24の検証計画/リンク/実行/PASS/測定coverageとは別。
完了条件は対象scope固定、cursor消化、資料不足なし、適用未決なし、対象評価済み、必要レビュー済み。ただし未知要求の不在を証明するものではない。scope変更で再評価し旧分母を保持。
### 7.3 受入追加
COMP-D01 100対象・10承認除外・60評価なら60/90。COMP-D02 未承認除外は分母残留。COMP-D03 0/0とunknownで率なし。COMP-D04 未取得図注で原文網羅完了不可。COMP-D05 高次未探索の表示。COMP-D06 旧scopeとの混在禁止。

## v0.31 検証義務抽出・網羅性台帳
[詳細仕様](../verification/verification-obligation-discovery-contract.md)。 原文棚卸し、17観点ID、条件分割、永続キュー、独立レビュー、分母と完了ゲートを定義。候補契約、正式統合・試験未済。
