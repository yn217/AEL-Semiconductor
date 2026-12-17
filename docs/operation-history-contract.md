# EXT-154 操作履歴・復元契約 v0.87
状態: 候補仕様、未実装。18/19/20/28/30/76/97章、EXT-149 worktree journal、EXT-150 SDK、EXT-153 review exportを補完。既存正本・schema v1を変更しない。

## 1. 目的
仕様、RTL、検証、関連付け、承認、AI提案、EDA取込の変更理由と因果関係を追跡する。操作履歴、実行ログ、Git履歴、監査証跡を区別。ローカル記録は認証済み監査証跡と称さない。履歴は変更の証拠であり設計の正しさの証明ではない。

## 2. 記録対象
|種別|記録する操作|
|---|---|
|SPEC|要求追加、条件変更、削除、適用性変更|
|RTL|外部差分観測、anchor再解決、階層変更|
|TRACE|リンク提案、承認、却下、範囲修正|
|VERIFY|パタン、義務、真理値表、系列、SVA変更|
|REVIEW|指摘、返信、解決、再開、承認、waiver|
|AI|提案、モデル/設定版、採否、実行attempt|
|EDA|取込、再parse、mapping、証跡失効|
|WORKTREE|予約、提出、統合、復旧、削除|
|EXPORT|資料生成、取得、失敗、機密除外|
|ADMIN|権限、policy、保持期限、移行|
閲覧・スクロール・選択は既定で永続記録しない。セキュリティ上必要なアクセス記録は別policy。外部Git編集は観測された差分として記録し実際の操作者を推測しない。

## 3. 論理データ型
OperationEvent {eventId,projectId,streamId,sequence,transactionId,correlationId,causationId?,actorRef,actorKind,identityAssurance,delegatedBy?,action,targetRefs,baseSnapshotId,resultSnapshotId?,expectedRevision,resultRevision?,beforeDigest?,afterDigest?,patchRef?,reason,policyRevision,approvalRefs,attemptRef?,outcome,occurredAt,recordedAt,previousHash,eventHash,schemaVersion}。
actorKind: human/ai/service/plugin/external/unknown。identityAssurance: local_claim/authenticated/verified_service/unknown。AIはprovider/model/configDigest/task/attemptを保持し、人の承認者IDを代用しない。
ChangeSet {id,baseRevision,operations[],readSet,writeSet,impactRefs,preconditions,artifactRefs,digest}。
HistoryCheckpoint {id,streamId,sequence,stateDigest,snapshotId,manifestRef,verificationState}。
RestoreProposal {id,sourceEventRefs,targetRevision,expectedHead,patchRef,impactRefs,conflicts,requiredApprovals,expiresAt}。
既存Review、EvidenceRun、Worktree journalへの参照を使用し二重正本を作らない。

## 4. 順序・因果
stream内sequenceはCoreが採番し一意。壁時計で競合解決しない。別stream間はcausation/correlationと依存関係を使い、全順序を仮定しない。UTC時刻と元offsetを保持。時計ずれを診断。
操作状態: requested/validated/committed/rejected/failed/cancelled/recovery_required。commit済みイベントは追記専用。訂正は新イベント。失敗した操作を成功変更として再生しない。
idempotency keyはproject/actor/action/input digestに束縛。同一key異入力は409。再送で二重承認や二重変更を発生させない。

## 5. 原子性と復旧
Core内の正本更新とcommitイベントは同一transactionまたはdurable outboxで結合。Git/FS/EDAとの境界はintent→外部操作→実体照合→result journal。外部操作の成功をDB書込だけで断定しない。起動時に未完intentを照合し、結果不明ならrecovery_required。無条件再実行禁止。
履歴保存失敗時は管理対象の変更を拒否。外部で既に発生した変更は隔離・再索引・観測記録し、失われた履歴を捏造しない。

## 6. 競合管理
expectedRevisionとsnapshot digestによるCAS。read/write setと意味依存閉包を比較。別ファイルでもFIFO full時push/pop仕様とRTL/SVA、AXI AW/W owner、NoC credit更新は意味競合候補。
AIの提案は候補領域に限定。承認後にheadが変化したら再preview・再承認。lease失効attemptは採用不可。後勝ち上書き禁止。独立変更の統合は実差分と必須検査で確認。

## 7. Undo/Redoと復元
UI一時状態のUndoと正本変更の補償操作を分離。正本Undoは逆patch候補を作り現行headに適用可能か検査。元イベントを消さない。Redoも新操作。
復元手順: 過去snapshot選択→原本/digest確認→差分生成→依存影響→競合検査→承認→新revision→再索引/再検証。旧承認やPASSを自動復活させない。
例: FIFO full時同時push/pop許可を元に戻す場合、受付条件、occupancy、memory collision、SVA、検証義務を再評価。後続の独立変更を巻き戻さない。外部EDA実行や資料配布はUndo不能として補償可能な範囲を表示。Git reset/force push/dirty消去は自動実行しない。

## 8. 再現性と改変検出
checkpointとcommit済み差分から状態を再構築しstateDigest照合。schema移行は元版と変換版を保持。原本欠落時は再現不能を表示し現行ファイルで代用しない。
canonical serializationとstream内hash chainで欠落・改変を検出。hash chain単独では管理者による全履歴再生成を防げない。共有運用では外部署名/信頼済みcheckpointを候補とし、鍵管理・本人性は別契約。
保持期限、legal hold、pin、容量制限をpolicy化。秘密値は最初から記録しない。削除が必要なpayloadは権限付き処理とtombstoneで欠落を明示し、保持されたhash/metadataの機密性も評価する。

## 9. GUI
History Workbench: 上部snapshot/profile、左フィルタ、中央仮想化timeline、下部drawerに変更前後・理由・actor・関連要求/RTL/検証・証跡。人/AI/外部観測をラベルで区別し色だけに依存しない。左右比較と選択位置を維持。
要求ID、階層、actor、task、日付、操作種別、結果、correlationで検索。因果グラフは選択範囲だけ展開。復元previewに変更対象、競合、再検証、不可逆操作を表示。旧版を現行として編集しない。

## 10. API/DB候補
history.query, getEvent, getChangeSet, getCheckpoint, reconstruct, previewRestore, commitRestore, verifyChain, export, getRecoveryStatus。
query cursorはstream watermark/filter/権限に束縛。preview tokenはhead/digest/policy/actorに束縛。commitRestoreは再認可と明示承認。
論理テーブル: operation_event, operation_changeset, history_checkpoint, operation_outbox, restore_proposal, history_integrity_result, retention_record。project/stream/sequence一意、targetRef逆引き、correlation/actor/time索引。既存台帳と関連付ける。

## 11. 性能・安全
追記batch、非同期索引、checkpoint間隔の容量/再生時間調整、差分圧縮、ページング、worker再構築。正本commitのdurabilityを性能のために省略しない。
暫定目標: 100万イベントで先頭ページ検索p95 300ms、選択イベント詳細p95 150ms（warm index）、履歴表示中UI応答p95 100ms。再構築時間はcheckpoint間隔別に測定。未計測。
project権限、機密原文、AI prompt/responseの保存範囲を制限。秘密・credential・ライセンス値を除外。履歴exportはEXT-153 redactionを再利用。任意patch/script実行禁止。

## 12. 異常コード
HIS-E01 revision_conflict、E02 snapshot_missing、E03 artifact_missing、E04 permission_denied、E05 duplicate_conflict、E06 chain_invalid、E07 checkpoint_mismatch、E08 journal_incomplete、E09 restore_conflict、E10 irreversible_action、E11 stale_approval、E12 retention_blocked、E13 storage_failure、E14 unknown_actor、E15 schema_incompatible、E16 lease_expired。既存状態を保護し再試行可否と影響範囲を返す。

## 13. 受入試験（未実行）
AT-154-01 人/AI/外部観測の区別。
02 不明actorを人と断定しない。
03 同一key再送で二重変更なし。
04 異入力key競合拒否。
05 時計逆行でもsequence順序維持。
06 DB更新と履歴の原子性。
07 Git操作途中crash復旧。
08 履歴保存失敗で管理変更拒否。
09 同一ID並行編集競合。
10 別path意味競合。
11 旧lease結果拒否。
12 Undoで元履歴保持。
13 後続独立変更を保持した復元。
14 復元後旧PASS自動復活なし。
15 不可逆操作の明示。
16 checkpoint再生digest一致。
17 欠落原本の再現不能表示。
18 hash改変検出。
19 権限変更後の閲覧拒否。
20 秘密値非記録。
21 保持期限とpinの競合保護。
22 100万件性能計測。
23 GUI旧版誤編集防止。
24 exportのredaction検証。
25 schema移行前後の再現性。
26 独立oracleで操作列と最終状態一致。
全件実行証跡必須。未実行をPASSにしない。

## 14. 実装順
P0 既存台帳・schema対応、P1 event/transaction/outbox、P2 検索・checkpoint、P3 GUI差分、P4 復元preview/commit、P5 AI/Worktree/EDA連携、P6 権限・保持・integrity、P7 crash/性能/独立受入。MVPを拡大せず後続拡張とする。署名基盤、共有認証、保持期間、checkpoint間隔は未確定。


## 15. 追加詳細：履歴の完全性と安全な復元
### 15.1 記録境界
requested/validated等の遷移は同じoperationIdを参照する別eventとして追記し、既存eventを書き換えない。transactionId単位で変更集合とcommit markerを固定する。正本への適用はcommittedかつ実体照合済みの集合のみ。rejected/failed/cancelledは監査対象だが状態再生の入力ではない。外部観測は観測時点のbefore/after digestを保存し、観測間に行われた個別操作の完全性を主張しない。actor、実行主体、承認者、外部Git authorの自己申告を分離する。
### 15.2 復旧判定
intentにbase digest、予定結果digest、対象、外部操作識別子、lease epochを保存。再起動時、実体がbaseと一致しても外部副作用の不存在が確認できなければ再実行しない。予定結果と一致し必要な証跡が揃えば回復commitを候補化しCASで一度だけ採用。どちらとも一致しない、観測不能、部分更新はrecovery_requiredとして対象を隔離。旧epochからの遅延結果は監査記録のみ。Git ref、作業ツリー、DB、EDA出力の各境界を別に照合する。
### 15.3 三者比較による補償
対象操作前B、操作後T、現行Hを固定し、stable ID・profile・instance・意味依存を単位として逆差分を作る。変更対象がHでTと同一ならBへの補償候補、Hが既にBならno-op候補、その他は競合。対象外の独立変更はHを保持する。削除・rename・ID再利用・依存閉包不明は自動補償禁止。テキスト一致だけで意味同一を保証しない。複数対象の一部だけを無断commitしない。復元後は影響する仕様リンク、検証義務、EDA証跡、AI回答、承認の鮮度を既存契約で再評価する。
### 15.4 半導体事例
FIFO Full時の同時read/write方針を変更した操作を戻す場合、後続の独立したコメント変更は保持するが、同じ受付条件やoccupancy式の後続変更は競合。AXI AW/W ownership変更は別ファイルのSVAにも影響。NoC credit初期値の変更はprofileごとに再検証する。RTL原本の変更は既存の編集権限と承認を必要とし、履歴機能に特権を与えない。
### 15.5 検索・完全性
検索結果には固定watermark、索引反映済みsequence、未索引範囲、保持期限による欠落、権限制限を表示。索引遅延時の0件を操作なしと断定しない。hash chain検査はsequence欠落、previousHash不一致、canonical digest不一致を区別。信頼済み外部checkpointがない場合は末尾切断や全履歴置換を完全検出できない。payload削除後は再現可能範囲を明示する。
### 15.6 Workbench連携
既存比較画面の関連線と選択位置を維持し、履歴の対象anchorから旧snapshotの仕様/RTL/検証へ移動。AI判断は右/下ドックで元回答と変更後のstale状態を区別。UI全面刷新は本契約の対象外。質問原文は保存許可の範囲のみ、CLI認証情報は記録しない。
### 15.7 追加受入（未実行）
AT-154-27 非commit操作の再生除外、28 外部副作用不明時の再実行禁止、29 予定結果照合と二重回復拒否、30 旧epoch遅延、31 三者比較で独立変更保持、32 同一意味対象競合、33 ID再利用拒否、34 部分補償拒否、35 索引遅延0件、36 末尾切断の検出限界、37 AI回答鮮度、38 旧snapshot関連線。正式schema/API/DDL、製品実装、性能・受入試験は未実施。
