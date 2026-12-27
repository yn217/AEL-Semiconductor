# 組合せ検証 API・永続化・通信契約 v0.27（REV-02B候補）
既存20・OpenAPI v1・index-v1.sqlは変更しない。追加契約は [OpenAPI候補](../../contracts/api/combination-openapi-candidate.json)、[派生索引DDL](../../contracts/db/combination-index-candidate.sql)、[永続作業DB DDL](../../contracts/db/combination-work-state-candidate.sql)。既存13パスをそのまま含む全体候補に、カタログGETを含む14パスを追加（合計27パス）。当初の13追加案は末尾のカタログ追加で更新された。実稼働や正式統合を意味しない。
## 1. HTTP・通信
GETはsnapshot/profile必須。profile不一致409、引数不正400、セッション不正401、禁止403、存在しないID404、競合409、モデル/参照不正422、内部500、対象未索引/利用不能503。正しい空集合だけ空成功。partialはdiagnosticsと対応するcomplete属性を表示。リストのcomplete属性がない場合はdiagnosticsを参照し完全索引と誤認しない。
envelope={snapshotId,profileId,data,diagnostics,nextCursor}。一覧limit既定100・最大200、既存500は変更なし。cursorはopaque、snapshot/profile/endpoint/正規化filter/sort/直前sort key/索引世代に結合。改竄、異条件再使用は400、破棄snapshotは404、世代不一致は409で先頭再取得。cursor形式・署名方式はDEV-001で決定し機密本文を入れない。順序はID昇順またはordinalの数値順とID tie-break。数値文字列はlength→ASCII順、比較に浮動小数点を使わない。cursorをoffset代わりにクライアントが生成しない。
決定表一覧はrecord、case一覧はitems/total/complete。totalはfilter後の既知総数、未評価分があり確定不能ならnull。state filterは該当状態の出力セルを一つ以上持つ行。case詳細未生成は503。操作matrixはsparse、same_edgeはoperation ID昇順を唯一の保存セル、GUI反転セルは参照。方向付きは保存方向を維持。caseCountはセル内distinct case ID、uniqueCaseCountは全filter範囲のdistinct case ID。ページ内件数の合算を禁止。高次ケースは複数ペアに出現し得る。missing/undefined/conflict/unknown/unplannedの判定はCore。
## 2. 書込・競合・承認
追加proposal endpointは expectedSnapshotId/profileId/expectedRevision/requestId/record を要求。expectedRevision=nullは新規IDのみ、整数は現行一致かつrevision+1のdraft。GapActionは専用endpointのみ。recordのlifecycle=draftを強制、ownerやReviewの有効性は既存認証規約で検証。original sourceは変更しない。成功結果はrecordId/recordRevision/newSnapshotId/requestId/approvalRequired=true。新snapshot未公開なら成功を返さない。API書込エラーでは正本を変更しない。
GapAction proposalはgap revisionと現在の有効headActionIdをCAS。CoreがAction IDとgapDigestを生成し、reviewState/dispositionを直接受けない。draft生成は状態変更でない。将来既存Review APIに承認対象kindを追加する際、承認直前に同じheadとdigestを再照合。後着は409。resolveは現行再評価参照・診断解消を検査。拒否/再評価の詳細はv0.26に従う。
requestIdはproject内一意、canonical request digestに結合。同一digest再送は認可再確認後に元応答を返す、異digestは409。副作用前にidempotencyを照合し、旧expectedSnapshotIdによる再送を新規書込としない。sidecar書込とsnapshot公開の原子性は94のjournal/世代方式が必要。draft用request journal（作業DBのwork_requestとは別）を正本公開と回復可能に結合する設計が残る。単なるSQLite transactionではファイルとDBの同時原子性は保証できない。途中障害は成功を返さず回復で公開/未公開を確定し再送を処理。
## 3. 派生DB
新規staging DBへindex-v1.sql後にcombination-index-candidate.sqlを適用する案。user_version=2は候補。正式統合まで既存DBを直接変更しない。comb_recordは既存recordへの参照でありroot schema統合後のみ実データ投入可能。全接続でforeign_keys=ON、json_validを使用。kind整合、profile、digest、scopeはCoreで検査。参照未解決はrecord/diagnosticに残し専用解決済み索引へ挿入しない。未解決表示を消さない。FK、index、全再索引同値を検証後に世代公開する。
comb_caseのordinalは任意精度10進文字列、DBのINTEGERへcast禁止。comb_case_cellはoutput単位。comb_occurrenceとcomb_pairは逆引き用。same_edge pairは対称正規化、同一operation対角も保存。semantic_keyは一意制約にしない。Gapのhead/stateは有効Review/ActionからCoreが導出し、索引から正本へ逆書込しない。
## 4. 永続作業DB
派生indexから独立したproject-local DBにexploration_run/item/attempt/dependency/work_requestを保存する。作業DBは復旧対象であり再索引・FTS削除で消さない。DBごとのuser_versionを分離。snapshotは外部IDで保持、runの入力はfrozen_input_jsonとdigestで固定し、必要な原本世代は参照中pinする。復元不能ならstale、現行への自動付替え禁止。M2は有限手動入力の列挙・分類のみ、AI/solver/external実行なし。
plan revisionごとに1 run。startは未開始のみ、pauseはqueued/running、resumeはpaused/partial（既存入力・予算の範囲内のみ）、cancelは非終端、canceledからresume不可。予算消尽時のpartialは旧runを履歴保持し、予算増加は新plan revision。completedは実行終了であり三段階完了の保証でない。pausing/cancelingは新claim停止、running leaseの完了/期限/明示取消を待ち確定。staleは再開不可。全操作でexpectedSnapshotId/plan revision/run revisionを照合し、startのみexpectedRunRevision=null。request結果と状態遷移は同一作業DB transaction。状態更新ごとにrunRevision増加。
## 5. 取引処理（実装擬似手順）
列挙: BEGIN IMMEDIATE→run状態・revision・input digest検査→最大200 targetを次ordinalから計算→target_key/ordinalの一意性と内容一致を確認してinsert→next_ordinal/exhausted/run_revisionをCAS更新→COMMIT。異内容の重複は異常であり無条件INSERT OR IGNORE禁止。障害は全rollback。totalは既知の場合のみ10進文字列、計算不能null。maxCasesは予算であり分母でない。
claim: BEGIN IMMEDIATE→run runningかつ依存条件成立を確認→queuedを安定順で取得→lease_token/lease_until/attempts/revision更新→attempt行追加→COMMIT。leaseはUTC時刻、期限の比較は正規化した時刻値、時計逆転時は安全停止。実際のtimeout/lease長はスパイクで測定決定。
commit result: BEGIN IMMEDIATE→run/target/input/lease token/expiry/revision検査→output_json/evaluation_status/diagnostic/status更新→attempt終了→run_revision更新→COMMIT。pausing/canceling時の既存leaseは正当な完了だけ受け入れ、取消済みleaseは拒否。lease失効は旧attemptにexpired記録しqueuedへ戻す。旧workerの後着を破棄。依存DAGの循環はCoreで拒否。再試行回数と制限の正式値は未決。
作業結果と派生DBは別transaction。永続outputを正としてsnapshot/evaluationDigest付きで派生索引へ冪等反映。未反映/失敗をpartialとして明示し、再起動で差分再構築する。両DBの同時commitを仮定しない。列挙完了=exhaustedかつ一意対象の登録完了、評価完了=有効判定済み、レビュー完了=必要承認済み。進捗分母の未知はnull。blocked/failed/unknownを有効評価に加算しない。
## 6. GUI連携
request context={project,snapshot,profile,endpoint,params,selectionToken,contextEpoch}。戻った応答はtoken/epoch/snapshot/profile一致時のみ選択反映。画面更新はサーバー結果に従い局所推定でPASS/approvalを作らない。書込中は二重submitを抑制し同じrequestIdで再送。409時は入力を保持、最新版差分と再ベース操作。503時は未索引理由と再取得、旧表示を保持。job APIは既存の整数Jobであり巨大件数を入れず、正確な進捗はCombPlanViewの10進文字列を使用。poll intervalは暫定1秒、非表示時停止/復帰時再取得、外部ネットワーク送信なし。
## 7. 検査範囲と未決
[API・DB・queueの受入29件](../../tests/contracts/combination-api-storage-cases.json) を登録。実サーバー、loader、正式schema統合、DDLの製品適用、並列worker、ファイルjournal、認証、完全cursor codec、独立レビューは未実施。既存13 pathの変更なしと候補refの構造検査を作成時に確認する。[DDL smoke runner](../../tests/contracts/check_combination_storage.py)を追加。SQLiteのメモリDBだけを使用し、外部キー、任意精度ordinal順、重複、snapshot分離、rollback、旧lease tokenの拒否述語、別DB保持を限定確認する。実worker・再起動回復・APIの合格証跡ではない。runnerは未実行。

## v0.28 同期更新
GET /combination/catalog を追加（追加14 path、合計27 path）。comb_recordのkind CHECKを追加10 kindに更新。既存API・index-v1.sqlは変更なし。
