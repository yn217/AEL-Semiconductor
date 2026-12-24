# AI長時間自律実行・中断復旧契約 v0.74（EXT-140候補）
## 1. 目的・範囲
35/80/81/85/86/87/98、v0.31/32/47/63/64/73を補完。数千対象の仕様・検証計画解析をAIの会話履歴に依存せず再開可能にする。M3永続schedulerと決定論的台帳、M4外部AI adapter。既存MVP/schema v1不変。自律実行は許可された時間・費用・作業範囲内のみ。正本編集・外部実行・承認は既存権限に従う。
## 2. 正本台帳
RunPlan {id,revision,projectId,snapshotId,profileId,scopeDigest,targetCatalogRef,targetInventoryDigest,enumerationPolicy,dagRef,contractDigest,contextPolicyRef,budgetRef,authorizationRef,terminationPolicy}。WorkItemは既存35/85を再利用し、key=(planId,revision,targetKey,role,lane)、inputDigest、dependencyRefs、state、attemptCount、nextEligibleAt、revision、lease、candidateRefs、diagnosticsを保持。生成候補数と処理済みtarget数を分離。TargetKeyはCoreが発行し、AIの自称「完了」を分母にしない。遅延列挙はFrontier {planRef,partitionKey,nextOrdinal,enumeratorVersion,scopeDigest,closed,knownCount}を保存。cursor進行とtarget登録/集計を同一DB transactionでcommit。未展開の分母はnull。分割・統合で旧keyの履歴を残す。
## 3. 状態・依存
既存queued/running/proposed/needs_review/blocked/failed/canceled/stale/reviewedを維持し、retry_wait/paused等はscheduler補助状態とする候補。Task処理完了=有効候補または根拠付き結果がcommit済み、承認済み/義務充足/PASSとは別。DAGの依存は成果物必要条件とreview必要条件を区別。循環を診断。readyは現行scopeかつ依存成立、authorized、予算内、nextEligibleAt到達。priority→aging→安定IDの順。blocked/failedの下流のみ停止し独立targetを継続。必須依存を勝手に無効化しない。失敗したtargetは再開対象の台帳から削除しない。
## 4. Lease・fencing
Lease {workItemRef,ownerId,attemptId,fencingEpoch,token,expiresAt,heartbeatAt,expectedRevision,schedulerGeneration}。claimはDB transactionでqueued/再試行可能状態をCASし一意attemptを作成、単調増加fencingEpochを払い出す。server側の基準時刻で期限管理し、heartbeatは同一token・epoch・generation・scopeでのみ延長。失効後の延長は不可。期限切れを検出したらattemptをinterruptedと記録、fenceを更新し再queue候補。旧workerを停止要求するが外部AI呼出停止は保証しない。旧token、旧generation、期限切れ、取消済み、revision不一致、inputDigest不一致の結果を現行採用不可。leaseは一時排他であり外部呼出のexactly-onceではない。外部処理はat-least-onceになり得るため結果反映の冪等性を保証対象とする。
## 5. 呼出・予算
Attempt {id,workItemRefs,scopeDigest,leaseRefs,contextManifestRef,providerRequestId,idempotencyKey,requestDigest,reservationRef,status,rawArtifactRef,acceptedTargetRefs,rejectedTargetRefs,usageRef,finishReason}。単一attemptまたは許可batchに対象key集合を固定。budgetはtoken/費用/呼出数/壁時計/実行期限を別管理。呼出前に上限見積りを原子的にreserve、残額不足ならpartial。hard capがprovider側で設定不可なら保守的予約＋制限を明示し保証しない。不明usageは0にせず予約維持/保守的精算、retry時も二重課金の可能性を考慮。timeout/通信切断後はprovider requestの状態を照会可能なら照会し、同request再送の冪等性はadapter capabilityで確認。不明な外部実行を無条件に再送しない。利用許可期限・上限超過・ユーザーpause/cancelをdispatch前に再照合。秘密/許可外資料を送らない。
## 6. 結果の採用
raw応答を隔離artifactとして保存・digest検証→対象keyごとに完全レコード抽出→schema/型/根拠/版/独立性検査→CAS。batchの未完成JSON全体を推測補完せず、明確にフレーム化され検証可能な完全レコードのみ採用。対象外・重複key・根拠欠落は拒否または候補隔離。許可済み複数候補/targetは候補IDで管理し、targetの処理数は一回のみ加算。ResultCommit {workItemRef,attemptId,leaseEpoch,inputDigest,resultDigest,artifactRefs,validationRefs,committedRevision}。idempotency key=(workItemRef,inputDigest,attemptId,resultDigest)、同一結果の再到着は冪等ack、同attempt異digestは競合診断。判定・成果物参照・WorkItem状態・集計・依存通知outboxを同一DB transactionでcommit。外部artifactは先にdurable staging/hash検証し、未参照stagingを後日GC。DBに存在しないartifactをcommit済みにしない。欠落対象は独立再queue、旧attempt原応答は履歴に残す。外部AIの結果commitと課金精算は別台帳で追跡。
## 7. Retry・障害種別
retryable: 一時transport/429/provider unavailable（許可の範囲で指数backoff＋bounded jitter、Retry-Afterある場合は遵守）、lease interruption、許可済みの一時的timeout。再分割: output length、context limit、対象batch過大。修正再試行: schema不正、空応答（同失敗の上限付き）。blocked: 原文不足、未承認資料、認証/権限、意味未定、budget、依存失敗。恒久不可: unsupported/取消、上限到達failed。retry回数と総時間上限をplanで固定（85の初期候補3回/120秒は設定例であり保証値でない）。原因が同じ失敗を無限ループしない。別モデルへのfallbackは明示許可、能力と独立lane条件を維持し、attempt metadataに記録。モデル変更で必要な比較をやり直す。失敗原因をAIが自分でPASSへ修正しない。
## 8. Context切替
新sessionへの引継ぎは会話要約のみでなくrun manifest、現行targetキー、必須根拠原文、承認済み判断、未処理/未決、依存成果物digestを再構築。古いconversation memoryは参考のみ。86の必須資料が入らない場合は対象分割、不能ならblocked。盲検lane間で回答を共有しない。長期実行中の仕様更新はrun scopeを凍結し新revisionへの移行proposal。旧結果の現行再利用は依存不変・digest確認・承認のある場合のみ。未処理keyは新版の意味へ無断置換せず対応・追加・廃止を記録。旧要求の未完了を隠さない。
## 9. Pause/Cancel/Resume
pauseは新規dispatch停止、in-flight完了を受入れるdrain pauseかtoken revokeするimmediate pauseを選択、既定は安全なdrain pause候補。cancelは終端要求を永続化しfenceを失効、外部cancel可能時は試行、未停止・費用不確定を別表示。ユーザー取消を勝手に再開しない。resumeは前提（許可/予算/入力digest/依存/能力/DB整合）を検査し、paused/期限切れ/再試行可能workを再queue。failedは理由解決・新しいretry許可を要求。cancel済み内容の再実行は新plan/明示再開承認と履歴を必要とする。既存候補は破棄しない。
## 10. Crash recovery
起動時にschedulerGeneration/leader leaseを確認し二重dispatchを防ぐ。旧workerをfenceし、DB WAL/transaction回復→manifest/required artifact hash検査→未確定outbox再配信→期限切れlease回収→未精算予約/外部requestの照合→集計を台帳から再構築→ready再計算。DB commit前crashは対象未完了のまま、commit後ack前crashは冪等ackで二重採用なし。原応答のみ保存のcrashは旧leaseを越えて採用せず新attemptの明示再検証候補。外部呼出済みDB記録なしの区間を減らすためtransactional outboxを使用、配送前後の重複呼出はadapter次第。98の整合backupを別領域へ復元し、復元前の外部request/leaseをそのまま有効化しない（新generation/fence、認可再確認、課金照合）。分断時は安全側停止。復旧不能な欠落artifactや破損DBはblocked、存在しない結果を再構築しない。
## 11. 完了・監査・画面
RunStatus=running/partial/paused/blocked/canceled/needs_review/scoped_complete/stale/error。全target inventory/frontier確定、すべての必須role/laneで有効結果、未決/失敗/未処理なし、レビュー方針成立の場合だけscoped_complete。未知仕様の完全性は主張しない。残り=既知対象数−一意有効処理対象数（未展開分母は率null）、別に未承認・不足・実行PASSを表示。UIは対象キー台帳、現在worker/lease、attempt履歴、retry理由、依存blocked、費用予約/精算/不明、再開位置、入力版、許可期限、停止/再開操作。例: 120対象で50件処理したら残70件、50出力が40対象なら残80件。1件停止でも独立対象が継続。RPO/RTO、処理throughput、二重採用、消失件数、再開時間/費用は実fault injection後に測定。正式schema/API/DDL未確定。
## 12. 受入
合成in-memory対象台帳で部分batch、冪等採用、lease fencing、復旧再queue、依存と予算判定を参考試験。実DB transaction、プロセスkill、外部provider/課金、分散clock/lease、独立評価、GUIは未実施。参照試験は永続性・exactly-onceを実証しない。
大規模RTLタスクのチェックポイントでは、未処理範囲を既存の範囲位置索引で
解決する。保存順と重複を保持し、座標とdigestが一致しない範囲は拒否する。
索引が利用できない並び順では必要なIDのみを走査する。
