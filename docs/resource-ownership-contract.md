# 資源所有権・排他制御契約 v0.52（EXT-115候補）
## 1. 範囲
43/89、combination-record-contract、transaction-lifecycle-contractを補完。M2手動定義、M3台帳評価、M4 AI候補。既存schema v1不変。
## 2. 型とidentity
OwnershipContract {id,revision,profileId,resourceRef,coordinateAxes,capacity,mode,acquireRule,releaseRule,reusePolicy,resetPolicy,sourceAnchorRefs}。既存ResourceDefinitionを参照し再定義しない。resourceKey=[instanceRef,resourceRef,canonicalCoordinates]。ownerKeyはTransaction台帳のkeyまたは明示的な主体ID。allocationKey=[resourceKey,epoch,generation]。generationは再割当ごとに更新、観測不能なら相関unknown。mode=exclusive/shared/counted。sharedは許可されるowner組合せと最大数を定義、countedは容量単位を明記。creditを物理entry所有権と同一視しない。
## 3. 状態と操作
ResourceLedger {resourceKey,allocationKey,holders,usedUnits,pendingReservationRefs,quality}。holder={ownerKey,units,acquireEventRef}。reserve/commit/cancel/acquire/share/release/transferを区別。grant提示だけで取得とはしない。reservationが容量を消費するか明示。transferは旧owner解放と新owner取得の原子的操作、許可規則がなければ不可。releaseは一致するallocationKeyとholderのみ。sharedの最後のholder解放と資源解放を区別。初期状態はreset prefixまたは承認済みcheckpoint。
## 4. 同時動作
同edgeは共通preで候補資格を判定し、競合解決後に効果を原子的commit。reusePolicy=pre_free_only/release_then_acquire/explicit_other/unspecified。release_then_acquireは明示仕様と同edge合成規則必須。入力配列順で優先順位を決めない。複数取得の合計容量、同一holder重複、二重解放を検査。reset優先と協調廃棄を別定義。異domainの順序は時間契約に従い未確定ならunknown。
## 5. 不変条件
exclusiveはholder数<=1、sharedは許可関係と上限、countedは0<=usedUnits<=capacity。単位一致と正整数を検査。予約消費を含む場合は二重計上禁止。取得/解放の保存則は同一epoch、既知初期値、明示された増減のみで評価。容量内でも誤owner、早期解放、旧世代解放、同一line重複は違反し得る。期限未定義の残留を直ちに漏れと断定しない。環境違反とDUT違反を分離。
## 6. 既存fixtureへの適用
FIFO REQ-FIFO-003/004/007: depth8、pre fullなら同edge readがあってもwrite不可、pre emptyならwriteがあってもread不可。中間occupancyは両受付可。論理占有と物理memory値を区別。
MSHR REQ-MSHR-001..007: 全bank共有4 entry、各2 waiter。line一意性はbank一致とは別。WAIT_REFILL同line mergeは空きentry不要、満員waiterなら別FREEへ逃がさない。同edge merge/refillは新waiterを含む。最後のresponse受理で解放、同edge再利用不可。最低番号FREEは評価案。
NoC REQ-NOC-002..006: output pending選択保持とpacket ownerを別資源として表現。head受理でlock、tail受理で解除、singleは同edge完了。credit0のreturn同edge利用不可。VC別creditはcounted台帳、credit=Cでsendなしreturnは環境違反。ネットワーク全体のdeadlock保証なし。
## 7. 探索と検査
同一/別resource、同一/別owner、空/残1/満杯、acquire×release×reset×stall、予約取消、世代再利用を33〜35へ登録。組合せ到達性と適用性は別軸。構造的排他と実行trace排他を区別。ResourceFinding {contractRef,scopeDigest,resourceKey,allocationKey,eventRefs,obligationRef,status,reason,expected,observed,sourceRefs}。観測不足unknown、期限未到達pending、旧版stale。有限traceのpassは範囲限定。
## 8. UIと性能
資源×Cycleの占有表、holder/予約/解放イベント、容量推移、競合要求と採用根拠を表示。元回路図固定、選択資源のみ強調。resourceKey/ownerKey逆索引、疎な区間履歴、期限heap、stream cursor。履歴不足はunknown、予算超過partial。正式schema/API/DDL未確定。
## 9. 受入
合成exclusive台帳の単一edge評価と実RTLを区別。独立gold、実装、共有/予約/transfer/CDC実行未済。DMA/Cache Bank固有規則は未定義のまま。
