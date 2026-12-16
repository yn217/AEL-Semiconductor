# v0.91 統合API・OpenAPI契約（候補）
20、combination-api-storage、combination-api-detail、95、v0.90を照合。api/openapi.json (3.1.0) の13 pathとcombination-openapi-candidate.jsonの27 pathを取得し、既存13 pathのJSON構造一致を確認。正式APIは変更しない。XREV2-004/005/013への解決候補。

## 1. API台帳
全pathは /api/v1 配下。既存13 pathを維持:
GET /snapshots/current, /entities/{id}, /documents/{artifactId}, /source/{artifactId}, /trace, /search, /patterns, /evidence/{id}, /matrix, /diagnostics, /jobs/{jobId}; POST /proposals, /reviews。
追加14 path候補:
GET /decision-tables, /decision-tables/{id}/cases, /decision-tables/{id}/cases/{caseId}, /operations, /interaction-cases, /interaction-cases/{id}, /interaction-matrix, /exploration-plans/{id}, /gaps, /gaps/{id}, /combination/catalog; POST /exploration-plans/{id}/actions, /gaps/{id}/actions, /combination/proposals。
既存pathのparameter/response/schemaを無断変更しない。M0/M1/M2の実装順は11に従う。追加型loader承認まで候補pathを正式公開しない。

## 2. 共通通信
GETのsnapshot/profileと応答snapshotId/profileIdを維持。currentのみsnapshot不要。既存job等の例外は現行OpenAPIに従い、変更は別レビュー。追加APIのenvelope={snapshotId,profileId,data,diagnostics,nextCursor}を維持。complete/totalは個別data契約。巨大件数は10進文字列/null。既存Jobの整数へ流用しない。
一覧上限は既存500、組合せ200（既定100）。cursorはsnapshot/profile/endpoint/filter/sort/index generation/last keyに束縛、opaque。改竄・異条件400、破棄404、世代競合409。正当な空結果とpartial/未索引を区別。source行範囲inclusive、Span末尾exclusive、Unicode座標は13に従う。
HTTP 400/401/403/404/409/422/500は既存Error {code,message,diagnosticId,retryable,details}。追加503は未索引/一時利用不能。retryableは安全な再試行可否であり自動再実行の許可ではない。機密原文・絶対path・stack traceを外部エラーに出さない。

## 3. 書込と再送
既存ProposalRequest/ReviewRequest/WriteResultは維持。追加書込はexpectedSnapshotId/profileId/expectedRevision/requestId。新規expectedRevision=null。ReviewはtargetDigestと有効headを再照合。
requestIdはproject内一意。認可確認→既存request照合→canonical digest/action/actor binding照合→同一要求なら元応答→異内容409→新規のみCAS→検証→journal→公開→結果記録。actor変更時は元応答を漏らさず認可拒否または競合。旧snapshot再送を新規変更にしない。
ファイルとDBの同時transactionを仮定しない。公開不明はrecovery_required、再送前にjournal照合。公開成功後のみ成功応答。通信切断は失敗確定を意味しない。既存Error.detailsに安全な回復情報を保持する候補。正本承認をAIやpluginに委譲しない。

## 4. 実行状態
既存Jobはqueued/running/completed/failed/canceled。組合せRunは専用CombPlanView。start未開始のみ、pause queued/running→pausing→paused、resume paused/partial→running（同一入力・予算のみ）、cancel非終端→canceling→canceled。canceled/staleは再開不可。予算増加は新plan revision。completedは実行終了で適合ではない。lease失効・旧attempt拒否。EXT-155 auditもこの制約を継承する候補。全操作CAS、runRevision更新。非終端状態を既存Jobに射影する場合は詳細状態を専用APIに残す。

## 5. 後続API名前空間（未承認、未公開）
|機能|候補path|段階|
|---|---|---|
|監査|GET /audits/{id}, /audits/{id}/items, /audits/{id}/findings; POST /audit-plans, /audits/{id}/actions|M5|
|履歴|GET /history/events, /history/events/{id}; POST /history/restore-previews, /history/restores|後続|
|出力|POST /review-exports; GET /review-exports/{id}|後続|
|EDA|POST /eda/import-previews, /eda/imports; GET /eda/imports/{id}|M3以降|
|AI|POST /ai/tasks; GET /ai/tasks/{id}; POST /ai/tasks/{id}/actions|M4|
|外部連携|GET /integrations/capabilities, /integrations/artifacts; POST /integrations/selections|後続|
論理操作名とpathの候補対応であり全操作の正式OpenAPIではない。作成・preview・commitを区別。preview tokenはactor/snapshot/policy/input digest/expiryに束縛。外部実行は許可・予算・機密policyを検査。未実装capabilityを広告しない。

## 6. 外部連携
95のCapabilityManifest/ExternalArtifactRef/SelectionMessageを再利用。回路図はmodule/instance/port/net ID、タイミングはsignal/slice/domain/edgeまたはabsolute tick+unit。元図の配置・配線を変更せずoverlay。異domain cycleを同一時刻と仮定しない。snapshot/profile/artifact digest不一致はstale。曖昧mappingは候補表示、架空接続禁止。correlationToken/originClientIdで選択ループ停止。外部停止時も本体閲覧継続。MCPは初期read-only、draft追加は明示capabilityと承認。実際の外部repo API/transport未確認。

## 7. GUIと性能
contextEpoch/selectionToken/endpoint/snapshot/profile一致時のみ応答反映。旧検索はabortまたは破棄、書込abortはサーバー取消と同義でない。409時入力保持・再base、503時旧表示と理由。viewport単位取得、sparse matrix、安定cursor、重複GET集約。pollは候補1秒、非表示停止、復帰再取得。push/SSEは後続候補、MVP必須化しない。暫定p95 warm API先頭ページ300ms、UI100msはfixture別に測定し既存目標を上書きしない。

## 8. OpenAPI統合手順
既存13 pathと参照schemaの互換比較→追加14 pathのrequest/response/enum/required/refs検査→record schemaと共通型の対応→error/cursor/CAS fixture→実サーバー契約試験→独立レビュー→正式採用。破壊的変更は新versionと移行案。汎用objectは19のCore検査を省略しない。operationIdの一意性、全ref解決、example検証、認可negative test、CLI/GUI同一結果をゲートとする。今回の比較はpath JSON構造のみで全schema互換性やOpenAPI validator実行ではない。

## 9. 受入候補（未実行）
API-U01 既存13 path互換、02 追加14 pathのref解決、03 snapshot/profile競合、04 cursor改竄、05 cursor世代変更、06 正常空/partial区別、07 503未索引、08 巨大件数精度、09 source Unicode、10 同一request再送、11 異digest競合、12 actor変更漏洩防止、13 旧snapshot再送、14 CAS競合、15 公開途中crash、16 response消失後再送、17 preview期限、18 AI承認拒否、19 pause lease、20 cancel再開拒否、21 予算増加新plan、22 stale attempt、23 旧GUI応答破棄、24 外部選択循環、25 異domain時刻、26 元図digest不変、27 外部停止、28 loopback/Host/Origin/CSRF、29 CLI/API集計一致、30 性能fixture。
既存API-AT/組合せ29件/SYS-95と対応付け、重複実行を整理。未実行はPASSにしない。

## 10. 残作業
正式OpenAPI統合ファイルの生成・validator実行、全schema互換比較、cursor codec、認証、journal、外部API実査、実サーバー試験、独立承認。今回既存機械契約を変更していない。次回v0.92 DB/DDL統合候補で正本公開とrequest journalの回復契約を詳細化する。
