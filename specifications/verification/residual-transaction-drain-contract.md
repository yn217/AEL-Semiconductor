# 残留Transaction・資源解放漏れ・Drain完了契約 v0.72（EXT-135候補）
## 1. 範囲
51/63/64、v0.46/49/50/52/53/54/65/66/67/69/71を補完。DUTが入力受付後に正常終端しない、資源を解放しない、旧epochの応答が混入する、検証環境が未完了を隠して終了する問題を独立検出。M3有限trace台帳・終了時監査、M4 AI原因候補。既存MVP/schema v1不変。無制限待機仕様を勝手に有限期限へ変更しない。
## 2. 対象契約
DrainContract {id,revision,profileId,scopeRef,transactionLifecycleRefs,resourceOwnershipRefs,creditRefs,completionPredicate,releaseRules,drainTrigger,admissionPolicy,requiredQuiescence,deadlineRefs,retentionRules,resetPolicy,environmentRefs,sourceAnchorRefs,reviewRef}。releaseRulesはtrigger、対象allocation/holder、許容window、phase、必要観測、例外を明示。QuiescenceTarget {kind,observableRef,expectedPredicate,activation,obligationRef}。kind=outstanding/resource_holder/reservation/pending_output/credit_debt/scoreboard/monitor_queue/other。DB上のqueue空やテスト終了のみをDUT空にしない。cacheのresident line、保持可能なデータ、返却未到着creditを一律0にする規則禁止。
## 3. 多層台帳
Transaction expected/observed、Resource expected/observed、Credit expected/observed、TB pendingを分離。v0.50のinstance/channel/epoch/acceptOrdinal、v0.52のallocation generationを参照。受付義務は仕様モデルから独立に計算し、誤受付をDUT実測で正解化しない。実accept ledgerは発生照合用に別管理。観測欠落、初期化不確定、別epoch、曖昧IDを明示。Transactionを完了させてもholder解放とは別イベント。entryとwaiter、packetとflit、親子transaction、予約とcommitを個別カウント。スコアボードの期待queueとactual未照合queueも別管理。
## 4. 保存則・整合
各同一scope/epochについて初期pending + 受付 = 正常終端 + 異常終端 + 残留pending（排他分類、retryを二重受付しない場合）。abort/discardは明示契約のみ、正常完了に数えない。Resourceごとに初期使用量 + acquire/reserve - release/cancel ± transfer = 使用量（単位と予約消費定義を固定）。共有entryは最後のholderが解放される条件を独立検査。合計一致でも誤owner、重複終端、未受付応答、旧世代release、誤VC returnがあり得るので各identityを照合。creditはVC単位で初期C-send+return、未返却 debt=C-credit（初期C、既知合法更新の場合）。debtは下流占有、転送中、返却中を含み得るので個々のpacketとの一対一関係を推測しない。容量飽和で違反を隠さない。
## 5. 時点と期限
終了eventとrelease deadlineはv0.46のlocal edge/qualified edge/absolute tick、pre/sample/postを使用。例えばB受理時にpost owner無効の仕様なら同edge postで検査し、次edgeまで待つ猶予を追加しない。期限inclusive末端の全必要観測後のみ期限超過を確定。前提・期待・観測が不完全ならunknown。未完了で無期限合法stallならpending、長期化は診断候補のみ。clock停止中local deadlineを壁時計で進めない。共有資源の最後のholder完了が未成立ならrelease義務はまだtriggerしていない。完了した後の残留と完了前の保持は別判定。Ready/valid提示のみではterminal/credit返却としない。
## 6. Drain・終了ゲート
DrainSession {id,runRef,contractRef,scopeDigest,startEventRef,startReason,admissionStopEvidenceRefs,progressAssumptionRefs,requiredTargetRefs,deadline,terminationEventRef,status}。phase=running→stop_admission→draining→quiescent→finalized。新規受付の停止はテスト側停止要求だけでなく承認済み契約の実観測を確認（既存受理分のchild処理/応答/返却は許容）。対象ごとの終了条件と環境進行（供給/ready/credit/clock）を別照合。全対象の必須観測が揃い、適法に終端・資源解放・TB queue解消し、明示した保持資源条件を満たすときのみquiescent_scoped。Drain義務の明示期限に違反した場合fail、期限前/上限なしはpending、観測欠落/不明環境はunknown。テストbench watchdog timeoutはinfra/termination診断であり設計の固定Latency違反を自動認定しない。終了時に強制queue delete/clearでPASSにしない。開始前に受付ゼロなら空状態検査は可能だが動作網羅は非適用。
## 7. Reset・Flush・再起動
reset scope、priority、epoch、abort/retain/restart/unspecifiedを固定。協調resetではin-flight廃棄・資源初期化・旧応答を阻止する環境条件を照合。未完了を廃棄した事実と正当性は別。abort済みTransactionの残留/旧epoch応答を新IDへ自動照合禁止。retain対象はreset後まで引継ぎ、partial resetは影響domain/holderのみ処理。epoch観測不能時は順序・協調環境の根拠がなければunknown。物理memoryや不要な保持値を論理valid/占有と混同しない。Flush完了通知と実際の全対象廃棄/排出を別検査。shutdown/power gatingの保持規則は対象IP根拠がある場合のみ。
## 8. 判定・回帰
ResidualFinding {id,scopeDigest,contractRef,transactionRef?,resourceRef?,allocationRef?,epoch?,kind,triggerRef,deadlineRef,observations,expected,status,reason,firstViolationRef,missingEvidenceRefs,relatedFindingRefs}。kind=pending_transaction/resource_leak/reservation_leak/credit_debt/old_epoch_response/scoreboard_residual/admission_after_stop/ledger_mismatch/other。status=pass/fail/pending/unknown/aborted/not_applicable/not_run/stale。環境違反とDUT違反を独立記録。必須failを優先する集約と個別原因を保存、観測欠落が別にあっても確実な違反は隠さない。pending/unknown/aborted（正常完了と異なる）を全PASSにしない。有限traceのquiescenceは永続的leak-free証明ではない。v0.54のdeadlock/livelock判定と区別。反例をv0.68で縮約し、v0.69の再発防止・v0.71のCoverage差分へ関連づける。
## 9. IP別具体例
AXI write arbiter（examples/axi_write_arbiter/specs/axi_write_arbiter.md REQ-AWA-004/005/007）: WLAST提示、最終W受理だけではownerを解放しない。B handshakeのpostでowner無効、次edge以降新AW。B stall無期限はpending、協調resetで廃棄。片側resetは対象外。
L2 MSHR（examples/l2_mshr/specs/l2_mshr.md REQ-MSHR-003/005/006/007）: 4共有entry、最大2 waiter。最初のwaiter完了ではentry保持、最後のresponse受理でpost FREE。merge/refill同edgeで新waiterも数える。pre FREEのない同edge再割当は禁止。reset時全FREE、旧refillは環境協調廃棄。
NoC（examples/noc_credit/specs/noc_credit.md REQ-NOC-001/002/004/005/006/007）: tail提示だけではowner保持、tail受理postで解放。packet終端とcredit debtは別。credit返却の固定上限なし。VCごとの未返却は下流・返却待機を示すが、それだけではcredit leakと断定しない。全credit=CのDrainは下流含む終了契約が承認済みの場合のみ要求。
同期FIFO（examples/sync_fifo/specs/fifo.md REQ-FIFO-001/004/005/008）: 論理queue非空でも読出し要求がないなら合法。空Drainを要求したテストに限定し、登録rd_validの残り観測も独立確認。resetで論理queue廃棄、memory物理clear不要。DMAなど未照合IPは将来の適用候補。
## 10. UI・処理
横軸Cycle、行にTransaction/parent-child/entry/holder/credit VC/scoreboard、accept/terminal/release/Reset marker、期限・残留物・待機理由を表示。expected/actualを別lane、欠落観測は0にしない。固定階層回路図から資源とownerを選択、原文・RTL・checker・波形へ移動。Drain一覧に待機中、期限超過、承認済み保持、観測欠落、旧epochを個別列表示。key index、generation ledger、期限heap、streaming cursor、sparse interval履歴、同edge atomic commitで大量traceを処理。予算/履歴evictionで検出能力を失う場合partial/unknown。再開は入力digest/cursor/leaseを原子的保存、過去証跡を保持。正式API/DDL未確定。
## 11. 受入
合成の単一clock post snapshot、単一資源の終了期限・Drain・epoch判定とcounted credit算術を参考試験。実RTL/UVM/波形adapter、共有資源を含む完全ledger、CDC、独立oracle、DB/GUI未実施。
