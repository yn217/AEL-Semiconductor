# Deadlock・Livelock解析契約 v0.54（EXT-117候補）
## 1. 範囲
60/91、v0.50 lifecycle、v0.52 ownership、v0.53 backpressureを補完。M3有限モデル、M4 AI候補。既存schema v1不変。組合せloop、資源循環待ち、進行性違反を別判定。
## 2. 型
ProgressContract {id,revision,profileId,scopeRef,obligationRefs,pendingPredicate,progressPredicate,terminalPredicate,assumptionRefs,fairnessRefs,resetPolicy,sourceAnchorRefs}。WaitNode {id,kind,instanceRef,resourceKey?,transactionKey?,channelRef?}。kind=transaction/resource/channel/environment。WaitClause {waiterRef,alternatives,guardRef,eventRef,sourceRefs,certainty}。alternativesは解除可能な選択肢のOR、各選択肢は必要条件のAND。空ORは解除不能、空ANDは即時可能と明示し、未取得情報を空集合に変換しない。WaitEdgeはwaiter→待ち先。v0.53原因→影響とは方向が異なる。
## 3. 静的候補
Channel Dependency Graphはrouting/profile/VC/escape pathごとに保持。資源取得順序、request/response、credit return、owner releaseの依存を抽出。SCCと自己loopを候補とする。OR代替、容量複数、guard排他、外部解除を無視してdeadlockと確定しない。CDGの非循環は対象モデルの仮定下でのみ意味を持ち、protocol全体の保証にしない。
## 4. 状態モデル
TransitionModelは91を再利用。stateに所有権、占有、credit、pending、protocol phase、必要な環境状態を含む。初期状態、合法入力、reset、clock進行、scheduler、fairnessを固定。全遷移が既知であることと到達性を独立確認。待ち集合Sに対し各未完了主体の全解除代替がS内の未成立条件に阻まれるかを調べる。ただし他主体の遷移で条件が成立する可能性を含め、閉包を遷移系で確認する。局所閉塞と全体停止を分離。idle、合法な終了状態、環境待ちをdeadlock扱いしない。
## 5. 判定
deadlock_candidate=循環/閉塞候補。deadlock_witness=到達済み状態と、対象進行義務が合法な将来遷移で達成不能である証拠（有限完全モデルの探索または適切なformal証明）。単一状態でprogress edgeがないだけでは不足。外部入力で解除可能なら永久閉塞と断定しない。resetで破棄することを正常完了と同一視しない。
livelock=状態遷移が継続しても対象義務が完了しない無限実行。有限モデルではprefix+loop witness、loop末尾と先頭の完全状態一致、合法遷移、pending継続、対象progressなし、fairness成立を検査。無限反復可能性を確認し、有限traceの反復だけでは候補。starvation=他主体は進行するが対象主体が無期限に完了できない実行。livelockと重複し得るため別軸。長時間stallは有限観測のみ。期限超過は時間契約違反でありdeadlock証明ではない。
## 6. Fairnessと証明
weak fairnessは連続enabledのactionがいつか実行、strong fairnessは無限回enabledのactionがいつか実行される（反復適用）。action identityとenabled条件を固定。承認済み仮定のみ使用し、矛盾・vacuity・対象pending到達性を検査。設計が保証すべきarbiter公平性を環境仮定に移さない。G(pending -> F terminal)等のpropertyはtransaction identityとabort扱いを明示。bounded_no_cexは非有界保証でない。初期M3は有限探索、外部formal連携は60。timeout/unsupported/partialはunknown。
## 7. 例
既存NoC REQ-NOC-004/007: ownerのflit待ち、credit枯渇、ready停止で他packetが待つ。有限packet、必要flit/credit/readyの進行仮定を保存。単一出力fixtureはネットワークdeadlock freedom対象外。
合成2資源例: T0がR0保持しR1待ち、T1がR1保持しR0待ち。取得後のみ解放、代替なし、外部解除なし、到達済みなら閉塞。R2への代替または独立releaseがあれば循環だけでは確定不可。DMA/Cache/NoC横断例は新規fixture候補で既存仕様事実ではない。
## 8. 探索・結果
静的候補→guard充足→到達性→解除可能性/閉包→fairness付き進行性。最短prefixはBFSの単位edge有限モデルに限る。反例を33〜35の組合せ、09の検証義務へ候補登録。solver witnessをsim実測にしない。ProgressFinding {scopeDigest,contractRef,kind,status,waitClauseRefs,assumptionRefs,witnessRef,proofRef,limitations}。status=candidate/witness/proven_absent/bounded_no_cex/unknown/not_run/stale。kind別、scope別。予算超過はfrontier保存、未探索を不存在としない。
## 9. UI
元階層回路図固定、待ち経路のみ強調。別paneにwait graph、AND/OR条件、資源保持者、解除代替、反例prefix/loop、波形、仮定を表示。構造候補と証明結果を分離。正式schema/API/DDL未確定。
## 10. 受入
合成有限有向遷移系の到達・完了可能性のみ簡易確認。fairness付き無限実行、RTL抽出、solver、独立goldは未実施。
