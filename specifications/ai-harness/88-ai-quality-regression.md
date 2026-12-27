# 88 AI品質評価・回帰試験 v0.15

## 1. 範囲
P1。14/24/26/35/36を補完。M2手動、M3決定論的探索、M4 AIを維持。既存MVPを拡張しない。

## 2. 機能要求
独立正解セット、故障注入、正常対照、未知ケースを版管理。precision/recall、span一致、重複、未定義発見、誤承認、未処理残数を別測定。

## 3. 処理契約
モデル・prompt・検索・入力digest・予算を固定し比較。失敗例を回帰セットへ追加、評価用正解の生成入力への漏洩禁止。
Task/WorkItemの既存契約を再利用。入力snapshot/profile、対象キー、入力digest、モデル・prompt版、試行、出力参照、診断を保存。候補と承認、処理完了と要求充足を分離。

## 4. Workbench
対象一覧、未処理、候補、blocked、failed、staleを表示。原文と候補を左右比較し、根拠へジャンプ。予算停止はpartial。承認なしに正本変更しない。

## 5. 受入
- AI-88-01: 条件反転、優先欠落、同名別scope、50件停止を評価。未実行をPASSにしない。
- AI-88-02: 中断・再開で対象消失なし。
- AI-88-03: 根拠不存在・版不一致を拒否。
- AI-88-04: AI候補を自動承認しない。

## 6. 未決事項
正式schema/API、adapter、実fixture、評価測定は未実施。初稿。

## 7. 評価・回帰詳細（v0.20）
### 7.1 データと実験
GoldSet {id,version,snapshotId,profileId,cases[],reviewerRefs,digest,split}。caseは対象キー、必須anchor/role/期待、許容代替集合、禁止候補、曖昧/未定義ラベル、正常対照、故障注入情報を持つ。開発用と評価用を分離。goldを生成・反証contextに入れない。独立担当が原文から作り、不一致は記録する。
Experiment {id,goldDigest,baselineKind,modelVersion,templateDigest,retrievalDigest,policyDigest,limits,repeatCount,seed?,temperature?}。26のA/B/C/Dを同じ入力で比較。モデルが非決定的な場合は複数試行と分布を記録（初期3回提案）。未応答や失敗も分母から除外しない。
### 7.2 指標
候補precision/recall、必要role recall、span一致/IoU、未定義検出、正常誤報率、誤関連、重複、幻覚ID、未処理対象、処理時間、token/費用、人修正時間を別集計。正解0のprecision/recallは26通りN/A。出力重複はrecallを増やさない。初期研究目標は26のrole recall 90%以上を維持し、実測・承認前は製品release基準にしない。不存在ID承認可能件数0、無断正本変更0は必須安全ゲート。
### 7.3 回帰
失敗原因をretrieval_missing/context_missing/generation_error/validation_error/review_error/scheduler_lossに分類。故障fixtureと正常対照をペア化。改善前後を同一goldで比較し、新規誤報と既存改善を別列表示。gold変更は別versionと理由、再計測を要求。測定結果はrun manifestで保存しDEMOを除外。
### 7.4 受入追加
QA-D01 3必要role中2検出でrecall=2/3。QA-D02 重複出力でrecall不変。QA-D03 空goldのN/A。QA-D04 正常対照誤報を計測。QA-D05 gold漏洩検出。QA-D06 50件停止で残数保持。QA-D07 未実行をPASSにしない。QA-D08 同一入力baseline比較。

## v0.33 パタン削減・検出能力
[詳細契約](../verification/verification-pattern-reduction-contract.md)。義務対応を保持する削減、故障注入、品質指標を追加。参照計算5件照合済み、Node runner全体と意味試験24件は未実行。正式統合未済。

## v0.34 IP別Oracle
[詳細契約](../verification/ip-independent-oracle-contract.md)。5 IP原文照合、33シナリオ候補。実行・独立gold承認・正式統合未済。
