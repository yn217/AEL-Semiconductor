# STR-11 OpenAPI候補
既存api/openapi.json 3.1.0、13 path、Error/Diagnostic/Job envelopeを確認。別ファイルで10 pathを定義。既存APIを変更しない。
## 1 操作
atoms/fragments/dependenciesは読取。search-jobs/impact-jobsは202受付、専用jobs GETで状態確認、結果GETでページ取得、cancel POST。ai-responsesは取込検査のみ。AI request生成はSTR-10未定義のため保留。既存proposal/review拡張も保留。専用job型は既存Jobとの互換性未確定のため既存job endpointに混入しない。
## 2 版・状態
GETはsnapshot/profile/indexDigest必須、POSTはContext必須。projectはローカル接続先に拘束し照合。requestIdはM2共通受付候補と整合、同actor/action/digest再送は同operation、異digestは409。202は完了でない。queued/running→completed/partial/failed/cancelled。cancelは協調停止、完了済み結果を破壊しない。結果はseal済み固定集合のみページング、未完了は409。partialは打切り理由とfrontierをdiagnosticsに記録（構造化frontier型は後続）。cursorはjob/snapshot/profile/index/order/limitに拘束、期限切れ409。候補順はSTR-04安定順。
## 3 エラー
既存Error/Diagnosticを再利用。400形式、401認証、404対象なし、409版/競合/未完了、422参照/意味不正、500内部、503索引未準備。権限詳細は既存契約と突合要。AI importはrequest digestと引用を照合、invalid/staleは承認不能。取込receiptは正本承認ではない。外部送信なし。
## 4 GUI
選択→atoms→候補job→poll→結果→原文span。selectionTokenはクライアント管理、snapshot/profile/index照合で古い応答破棄。右/下dock、左右/上下を維持。既存trace APIで承認済みリンク取得。
## 5 受入候補
A01 既存13path非変更、A02 GET必須版、A03 202未完了、A04 poll、A05 完了結果、A06 partial、A07 cursor混用、A08 期限切れ、A09 cancel、A10 完了後cancel、A11 同request再送、A12 異digest、A13 profile不一致、A14 index不一致、A15 AI架空引用、A16 stale回答、A17 承認非変更、A18 旧選択応答、A19 503、A20 外部ref解決。未実行。
## 6 残件
OpenAPI validator・外部ref検証未実行。STR-10限定6型を参照。AI request、詳細検索budget、変更集合、構造化frontier、正式認証/権限、共通Job統合、正式proposal/review、HTTP固定vectorは未完成。正式採用前にSTR-09差分とM2候補をレビューする。
