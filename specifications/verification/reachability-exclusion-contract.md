# 到達性解析・除外承認契約 v0.65（EXT-128候補）
## 1. 範囲
91/60、v0.63/64を補完。M3有限状態探索と外部formal adapter、M4 AI候補。既存MVP/schema v1不変。条件SAT、仕様モデル到達性、RTLモデル到達性、実行観測、義務の適用性を独立管理。AI判断だけで除外禁止。
## 2. データ契約
ReachabilityTask {id,snapshotId,profileId,modelRef,modelDigest,sourceLayer,initialRefs,transitionRefs,environmentRefs,targetRef,observationPhase,bound,abstractionRef,engineVersion,limits}。sourceLayer=spec_model/rtl_model/synthetic_model。StateTarget {predicateRef,domainRef,phase,resourceBindings,historyMonitorRefs,obligationRefs}。状態/入力の型、bit幅、符号、時点、reset、clock scheduleを固定。履歴依存の目標はmonitor状態を含める。未定義の初期条件や遷移を任意値・自己ループに置換しない。初期M3は単一domain・既知二値を対象、非対応4-state/CDCはunknown。
## 3. 初期状態と環境
power-on未初期化、reset前、reset edge後、warm/partial reset、任意seedを区別。reset後をs0とする場合はreset edgeをboundに含めない。resetから到達可能という主張に任意seedを使用しない。環境仮定は原文anchor、適用mode、承認、期限、由来を固定。初期条件と仮定の充足性、各深さの経路存在、dead-endを診断。矛盾仮定や空初期集合はinconsistent/unknownでありunreachableではない。仕様で拒否すべき刺激を環境仮定で排除しない。
## 4. 有限探索
有限状態・入力が完全に定義された場合、BFSを初期実装候補とする。初期集合をdepth0として登録し、各frontier状態から全合法入力と全許容次状態を展開。初回訪問depth、親状態、入力、edge/phaseを保存。状態hash衝突は正規状態比較で解決。対象に履歴・時間・公平性依存がある場合、monitor/clock/残余条件を状態へ含めるか統合しない。状態の欠落・遷移unknown・予算停止があれば固定点証明不可。全初期状態を含み全後続を展開して新規状態がなくなった場合のみ有限モデル内の閉包完成候補。bound到達と固定点を区別。到達集合の最短距離は完全なBFS層が成立した範囲のみ保証。
## 5. BMCと証明
91に従い各j=0..kで I(s0)∧E_j∧T^j∧Target(sj) を個別または同値incrementalで検査。途中終了経路を長さkへ強制延長しない。最初のSATは到達witness、より短い全jがUNSATの時のみ最短。全UNSATはbounded_no_witness、unknown混在はunknown。非有界証明は完全有限閉包、または外部inductive invariant/PDR等の証明候補。Invariant JはI⇒J、J∧E∧T⇒J'、J⇒¬Targetの全条件を同一モデルで確認。k-inductionはbase/stepと補助不変条件の有効性を区別。外部tool報告と独立証明検査を分離し初期M3 solver単独に非有界証明を要求しない。
## 6. 抽象化
AbstractionContract {concreteModelRef,abstractModelRef,relationRef,direction,propertyMappingRef,proofRefs}。過大近似は全具体初期状態と遷移の包含、目標写像を保証した場合のみ抽象非到達から具体非到達を導出可能。抽象SATはspurious候補、具体化/replay必須。過小近似SATは具体経路として検証後に使用、UNSATは除外根拠不可。dataを縮約したoccupancyモデルはdata順序・pointer・memory不具合の非到達を証明しない。抽象化根拠不明はunknown。
## 7. 結果と再現
ReachabilityResult {taskRef,scopeDigest,status,assumptionStatus,exploredDepth,frontierCount,closureComplete,witnessRef,proofRef,limitations,diagnostics}。status=reachable_model/bounded_no_witness/unreachable_proven_scoped/unknown/timeout/error/unsupported/not_run/stale。Witnessは初期状態、全入力、状態列、目標phase、仮定、対応obligationを保持。独立validatorで型/初期/各遷移/環境/targetを検査し不一致はerror。solver witnessとRTL実測を分離、RTL replay不一致はモデル差分候補。cacheは全入力digestとengine/version一致、timeoutを恒久非到達にしない。
## 8. 除外ゲート
ExclusionProposal {obligationRef,targetRef,proofRef,scopeDigest,modelSource,assumptionRefs,applicabilityReviewRef,decision,reason}。到達不能は適用性NAと同義でない。bounded_no_witness、timeout、部分探索、過小近似UNSAT、AI判断、未承認仮定は除外不可。RTL非到達でも仕様が要求する動作なら設計不整合候補、仕様義務は残す。禁止刺激の拒否/エラー義務も残す。仕様モデルの非到達証明と仕様上の適用除外根拠、抽象化妥当性、独立レビュー、人承認、現行digest一致を要求。承認済み除外も分母と理由を表示、変更でstale。過去の証跡を改変しない。
## 9. 実行計画
対象ごとに条件SAT→初期/環境妥当性→有限BFS/BMC→必要なら外部証明→witness検証→仕様/RTL比較→除外レビュー。条件SATだけで到達を主張しない。BFSはfrontier/visited/parentをchunk保存、予算停止partial、lease/digestとcursorを原子的にcommit。証明タスクの失敗で独立対象を止めない。
## 10. FIFO合成例
既存examples/sync_fifo/specs/fifo.mdのREQ-FIFO-004/005/007を根拠に、DEPTH8のoccupancyのみの参照遷移を定義。s0=reset edge後0、入力rst_n/wr_en/rd_en各二値、dataは射影外。reset=0で次値0、それ以外はpreから受付判定。depth kまでの到達occupancy=0..min(k,8)。Full最短8 edge、depth7の未到達は非有界証明ではない。有限閉包は9状態、occupancy=9はこのモデルで非到達。ただし実RTLのoverflow不具合や全FIFO機能の非到達は証明していない。禁止されたFull write受付を検証義務から除外しない。
## 11. GUI
Operation Matrixの各条件に仕様許容/仕様モデル到達/RTLモデル到達/実観測/適用性を独立列表示。状態遷移一覧、最短witness候補、edge表、仮定一覧、bound、証明範囲、未探索frontier、除外レビューへ移動。回路図の固定階層と原文を同期。正式schema/API/DDL未確定。
## 12. 受入
合成occupancy BFS、短い終端経路、除外ゲート簡易対照を確認。実RTL、SMT、外部formal、独立証明検査、DB、GUIは未実施。
