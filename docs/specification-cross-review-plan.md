# 全仕様横断レビュー・正式契約確定計画 v0.24
01〜100の基本/詳細文書が揃った段階の次作業。今回の詳細化は全文書の逐条監査ではない。既存REV-01〜06とREM台帳を維持し、以下の監査成果物を追加する。
## 1. レビュー入力
baseline commit/tree digest、対象文書/Schema/OpenAPI/DDL/fixtureのmanifest、規範優先関係、既存DEV/REM、受入ID。文書を節単位に分け、未読・矛盾・重複・未決・修正・再確認を記録する。
## 2. レビュー作業
|ID|対象|成果物・終了条件|
|---|---|---|
|REV-01A|01〜100の各節・用語・相互参照|全節台帳、矛盾/重複、規範優先、修正差分|
|REV-01B|要求/受入IDとstage|重複/欠落ID検査、MVP/後続明示|
|REV-02A|33〜36と19の正式型|機械可読Schema・正常/異常fixture・参照検査|
|REV-02B|20と追加API/SQL|OpenAPI・DDL・migration・互換性契約|
|REV-03A|sync FIFO|仕様/RTL/SVA/パタン・独立期待値・実行runner|
|REV-03B|複雑IPとSoC|後続fixture計画と依存、未実行の明示|
|REV-04|DEV-001〜020とREM-001〜055|要求/受入/タスク対応表、依存と完了条件|
|REV-05|M3〜M5|詳細拡張を段階別に分離|
|REV-06|実UI・性能・安全・運用|実装後の再現手順と独立証跡|
## 3. 重点確認候補（未解決）
- API引数名: 20のsnapshot/profile/expectedSnapshotIdと後続案のsnapshotId/profileId/baseSnapshotIdを照合。正式API優先、互換変換を明示。
- 一覧limit: 20の最大500と33〜36案の200をendpoint単位で確定。
- ショートカット: 03のF8/Shift+F8と78案のF4/Shift+F4。既存規範を優先しブラウザ衝突を試験。
- divider double-click: 03の均等と77案の既定比率復帰。正式操作を確定。
- 91のP0等の詳細化優先度と各MVP stageの混同禁止。状態enum、診断IDの名前空間（24のGAPと監査GAP）をレビュー。
- 09/19の正式checkpoint状態と各拡張表示状態を分離。MVP正本への未知field追加禁止。
## 4. 判定
レビュー記録は {reviewId,document,section,sourceDigest,reviewState,findingRefs,changeRefs,evidenceRefs}。未読を合格にしない。規範変更には根拠・差分・承認。正式契約変更は正常/異常fixtureを伴う。詳細化文書数100は実装準備完了を意味しない。
## v0.25 第1回実績
[横断レビュー第1回](specification-cross-review-round1.md) を参照。重点15件、文書整合11件（実装・承認未済）、正式契約の未決4件。全節レビューは未完了。
