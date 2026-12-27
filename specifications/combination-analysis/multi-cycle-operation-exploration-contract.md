# 複数Cycle動作組合せ探索契約 v0.64（EXT-127候補）
## 1. 範囲
34/35、v0.26/32/46/63を補完。真理値表の各行だけでなく時間順序、重複、繰返し、介入による仕様・検証不足を検出する。M3有界探索、M4 AI候補。既存M2手動登録、schema v1、rule-1のoffset=0制限は変更しない。RTL生成は対象外。
## 2. 入力と時点
SequencePlan {id,revision,snapshotId,profileId,catalogDigest,transitionModelRef,initialStateRefs,environmentRefs,obligationRefs,maxEdgesByDomain,maxOccurrences,maxInFlight,delayPartitions,alphabetRefs,limits,engineVersion}。時間とphaseはv0.46を使用。単一domainを最初の自動列挙対象、異domainは共通tick/clock scheduleが承認済みの場合のみ展開。同tickの複数domainは同一domainのsame_edgeとは別。edge数Hは初期preからH回のedge遷移、最終postを含む。次edge観測を要求する義務には追加edgeが必要。H=0は初期状態のみ、動作検証PASSではない。
## 3. 動作とTransaction
Occurrenceは既存InteractionCaseを再利用しoperation/phase/step/transaction/resourceを保持。request/present、accept、start、complete、abortを区別。TransactionKey={sourceInstance,channel,id,acceptOrdinal,epoch}。未受理要求をinflightへ追加しない。同一ID再利用時はordinal、reset後はepochで区別。ただしRTLが持つIDとモデル内部識別子を同一視しない。相関不能時はunknown。動作継続区間は開始/完了phaseと端点包含規約を固定。途中traceで未完了ならopen intervalとして扱う。
## 4. 遷移意味
SpecTransition {guardRef,preStateRefs,inputRefs,acceptedEvents,postAssignments,observations,sourceRefs,reviewRef}。同edgeの全条件を共通preで評価、明示優先/merge規則でpostへatomic commit。順次代入で優先順位を捏造しない。競合更新、未定義、非決定的許容集合を区別。holdは根拠ありの状態維持、unknownは任意の許容値ではない。物理的に提示可能な禁止刺激も拒否/異常の期待を探索。環境が禁止する刺激は別分類。状態はoccupancy等に加えpointer、data順序、owner、credit、inflight、pending response、reset epoch等の義務依存を保持。
## 5. シーケンス生成
単発からH edgeまでの入力alphabetを列挙、idleも明示。A→B/B→A、A→A、同edge、A継続中B、同時完了、解放→再獲得、連続/間欠、reset/error/flush/停止介入を別family。phase順序と同一/異資源・transactionを展開。時間差は0（同edge）と正差を区別、最小/最大/前後を分割。maxInFlightは探索上限でありIPの実容量ではない。境界を超える候補をout_of_scopeに記録。H固定・毎edge K通り・初期状態I通りの生の入力列数は I*K^H。長さ1..Hを別対象とすると I*sum(K^j,j=1..H)。prefix共有は探索最適化であり件数削減とは別。未知alphabet/初期状態は分母null。
## 6. 探索手順
初期状態→prefix→次刺激候補→共通pre評価→合法性/到達性/期待/観測→子prefix生成。BFSは短い不足例を先に得る初期方針、長い境界到達はtarget-directed/SMTを追加候補。初期状態を任意設定する場合は仮のseed stateと明示しresetからの到達性を主張しない。遷移未定義で探索を止める場合、子孫はunknown/deferred、非到達扱いしない。H到達は有界探索終了で非有界保証ではない。
## 7. 爆発抑制
prefix cache、遅延列挙、bit精度の状態hash、承認済み制約によるprefix UNSAT枝刈りを使用。状態が一致しても過去のoperation順序、pending temporal obligation、資源identity、残りbound、必要coverageが違えば統合禁止。統合には対象義務に対する状態射影と未来観測同値の根拠を要求。独立動作のpartial-order reductionは相互enable/disableなし、交換前後の状態と対象観測・義務が等価、時間/優先/公平性依存なしを確認した場合のみ候補。判定不能なら両順序を残す。代表値・pairwise・ランダム探索は完全列挙の代替でない。削減前分母と証明付き削減範囲を別管理。
## 8. 時系列不足探索
v0.63の条件差分をtrace predicateへ拡張。初期条件 I(s0)、環境E、遷移T(si,ui,si+1)、義務C(trace)、承認済みchecker充足H_i(trace)から不足式 I∧E∧∧T∧C∧¬∨H_i を構成。状態/phase/時間boundを固定。式が未定義ならsolverに投入しない。SATはモデル内witness、UNSATは同一bound/仮定限定。仕様許容とRTL到達性を分離。刺激、状態更新、保持、応答、順序、期限を独立checkpoint。witness縮小は初期条件/合法性/不足義務を保存し、失敗例の最短性は証明時のみ。
## 9. 永続化と完了
SequenceFrontier {planRef,revision,prefixKey,nextChildOrdinal,stateDigest,historyDigest,pendingDigest,remainingBounds,status,proofRef}。WorkItem/cursor/生成case/集計を同一transactionでcommit。leaseとdigest不一致の遅延書込拒否。完了は列挙、評価、レビュー、計画充足を独立。scope内の未探索、未判定、部分結果、証明付き枝刈り、承認除外、scope外を区別。budget停止partial。全prefix評価でも未知仕様や無限時間の進行性を保証しない。
## 10. FIFO参照例
既存examples/sync_fifo/specs/fifo.mdの32x8、同期active-low reset、非fall-through、REQ-FIFO-001〜008を使用。Full同時要求→次edge Writeではoccupancy 8→7→8、write受付0→1。Empty同時要求→次edge Readは0→1→0、read受付0→1。連続拒否→空き→再write、read応答→reset、wrap→次writeを別シナリオ。pointer/data/memory/rd_valid/rd_dataの期待は別checkpoint。read受理edgeのpost登録と次edge外部観測を区別。reset中の物理memory clearは要求しない。X/ZはTBD。初期full等は仮seed state。3bit入力rst_n/wr_en/rd_enで固定初期状態・H=3なら512入力列（wr_data値未展開）。occupancyのみの探索を全FIFO網羅としない。
## 11. GUI
Operation MatrixのセルからSequence tableへ展開。縦はOperation/Transaction/資源/信号、横はedge、pre/sample/postを分離。入力、仕様期待、RTL実測を別laneに表示。繰返しや省略範囲を明示し、未定義を0/保持にしない。最初の不足checkpoint、反例、順序逆転ケース、探索上限、削減根拠へ移動。固定階層回路図と原文を同期、フローチャートへの置換は不要。正式schema/API/DDL未確定。
## 12. 受入
参照FIFOの合成queue遷移、入力列数、状態射影の簡易対照のみ確認。実RTL、SMT、到達性、独立oracle、永続DB、GUIの実装試験は未実施。
