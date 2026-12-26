# 組合せ検証 API・永続化詳細 v0.18（契約レビュー案）
既存20/OpenAPI v1の共通envelope、snapshot/profile、エラーを維持。以下は追加候補であり既存正式schemaを変更しない。
|Method/path（/api/v1配下）|入力|data|
|---|---|---|
|GET /decision-tables|snapshot,profile,cursor,limit|items:Table summary[]|
|GET /decision-tables/{id}/cases|同上,filter,sort|items:Case[],total（文字列/null）|
|GET /decision-tables/{id}/cases/{caseId}|snapshot,profile|Caseとセル根拠|
|GET /operations|snapshot,profile,cursor,limit|OperationDefinition[]|
|GET /interaction-cases|同上,operationA,operationB,relationKind|InteractionCase[]|
|GET /interaction-matrix|snapshot,profile,relationKind|operationIds,cells（疎形式）,uniqueCaseCount|
|GET /interaction-cases/{id}|snapshot,profile|InteractionCase|
|GET /exploration-plans/{id}|snapshot,profile|Plan,進捗,状態|
|POST /exploration-plans/{id}/actions|expectedSnapshotId,profileId,expectedRevision,action:start/pause/resume/cancel|Job参照|
|GET /gaps|snapshot,profile,kind,reviewState,cursor,limit|GapRecord[]|
|POST /gaps/{id}/actions|expectedSnapshotId,profileId,expectedRevision,action,reason,anchorRefs|WriteResult|
全GETは固定snapshot/profile必須。cursorはsnapshot/profile/filter/sortと結合し不一致400。追加一覧APIのlimit 1..200（初期要求100、既存API最大500は維持）。存在しないID404、未索引503、競合409、型/参照不正422。空一覧は正常な0件のみ。UIで判定を再実装しない。書込は既存認証・承認契約に従う。表/動作の作成編集は既存proposal APIを拡張する案（payload正式化は別レビュー）。
派生DB候補: decision_table(snapshot_id,id,json), decision_case(snapshot_id,table_id,case_id,ordinal,json), operation_def(snapshot_id,id,json), interaction_case(snapshot_id,id,json), interaction_occurrence(snapshot_id,case_id,occurrence_id,operation_id), gap_index(snapshot_id,id,kind,review_state,json)。各複合PKとsnapshot FK、case→table FK、occurrence→case/operation FK。正本はsidecar、派生DBは再構築可能。plan/cursor/work itemの永続状態は派生索引と分離し、再索引で消さない。正式DDLとmigrationはDEV-019/020契約レビューで確定。
受入: ページ重複なし、旧cursor拒否、409で正本不変、空/未索引区別、snapshot混在拒否、疎matrixの対称二重集計なし。未実行。

## v0.25 引数規約
応答envelopeのsnapshotId/profileIdは20を継承。GET queryはsnapshot/profile、書込の版照合はexpectedSnapshotId/profileId。baseSnapshotIdはdraftの由来としてのみ保持。旧案のquery aliasは実装しない。503と追加endpoint、書込payloadは正式OpenAPIレビュー対象。

## v0.26 型参照
[組合せデータ契約](combination-record-contract.md) の候補型に合わせて次回OpenAPI/DDLを改訂する。今回APIの正式追加なし。

## v0.27 機械契約候補
[API・永続化・通信契約](combination-api-storage-contract.md) を追加。候補OpenAPIでは /gaps/{id} と /combination/proposals を追加し、GapActionは承認前draft、一覧のdata/envelopeを明示。旧表は経緯として残す。正式APIは未変更。
## 正規読取経路

`contracts/api/openapi.json` に決定表、ケース、操作、動作ケース、行列の
読取経路を登録した。対象 profile の正規レコードがある場合はそれを優先する。
正規レコードがない場合の旧プレビューは `COMB-PREVIEW-SOURCE` 診断で識別する。
カーソルは snapshot、profile、フィルタ、索引世代に結び付く。
行列の未計画件数は未評価であり、診断に明示する。
