# Transactionライフサイクル契約 v0.50（EXT-113候補）
## 1. 範囲
51/64/74、v0.46時間契約を補完。M3の有限trace ledger、M4 AI候補。既存schema v1不変。実装状態名と抽象ライフサイクルを分離する。
## 2. 型
LifecycleContract {id,revision,profileId,instanceRef,identityScope,acceptEvent,states,transitions,terminalKinds,orderingRefs,resourceRefs,resetPolicy,temporalRefs,sourceAnchorRefs}。Transition {id,from,to,eventKind,guard,effects,sourceAnchorRefs}。LifecycleEvent {id,eventRef,kind,correlationFields,resourceBindings,payloadRef,origin}。origin=expected/observed/solver_candidate。LedgerEntry {transactionKey,epoch,acceptOrdinal,state,acceptedAt,parentRef,childRefs,resourceRefs,terminalRef}。keyはinstance/channel/identityScope/epoch/acceptOrdinalの構造化tuple。外部IDだけで一意としない。観測にordinalがない場合は承認済み順序規則で照合し、曖昧ならunknown。内部keyを外部観測可能と仮定しない。
## 3. イベントと実行
request提示は受付でない。acceptで生成、start/allocate/transfer/complete/response/releaseは契約で区別。retryは同一性と副作用を明記、abortは許可条件のみ。terminalはsuccess/aborted/error等を契約で定義。response提示と受理を区別。共通preで同edgeイベントを評価しpostを一括commit。依存する同edge効果は明示合成規則必須。順序不明を入力配列順で解決しない。初期ledgerはreset prefixまたは承認済みcheckpoint、観測欠落はunknown。状態遷移のguard重複/欠落は候補診断。
## 4. 不変条件
受付数 = 未完了数 + 正常終端数 + 異常終端数（同一scope/epoch、初期空、分類排他、再試行を新受付としない契約の場合）。親子transactionは別台帳で数える。未受付応答、重複終端、禁止順序、過剰outstanding、資源二重割当、解放漏れを別義務。終端後のresource残留は契約上解放期限を超えた場合に違反。共有資源は参照集合で管理し、子1件完了で親資源を解放しない。creditはtransaction数と別ledger。環境違反とDUT違反を分離。
## 5. 時間とreset
期限はv0.46参照。trace終了時の未完了はpending、期限超過が観測できればfail、観測欠落はunknown。無制限stallに固定期限を作らない。resetはabort/retain/restart/unspecified、epoch切替と旧応答識別根拠を保存。外部ID再利用後に旧応答を識別できない場合、協調廃棄の環境証跡なしに正常と断定しない。
## 6. IP適用
AXI Write Arbiter REQ-AWA-001..007: input AW accept→target AW accept→AWLEN+1 W accept→owner B accept。owner解放はB受理、最終W提示/受理だけでは解放不可。次AWは次edge以降。LEN/LAST/BID違反は環境軸。1 outstandingの評価subsetのみ。
MSHR REQ-MSHR-001..007: entry lifecycleとwaiter request lifecycleを分離。1 entryに最大2 waiter、memory commandはentryにつき1回。同edge merge/refillはpre WAIT_REFILLの空き判定とpost waiter集合への追加を合成。最後の応答受理でFREE、同edge再割当はpre FREEのみ。
NoC REQ-NOC-002..006: head受理でpacket lock、body/tailのみ、tail受理で解放、singleは同edge終端。credit/popはflit受理に対応しpacket完了とは別。credit returnはVC単位、packet IDとの一対一対応を推測しない。
## 7. 評価結果
LifecycleFinding {contractRef,scopeDigest,transactionRef,eventRefs,obligationRef,status,reason,expected,observed,sourceRefs}。pass/fail/pending/unknown/not_applicable/aborted/not_run/stale。有限traceのpassは範囲限定。環境違反は別軸。重複判定には終端履歴または完全な観測範囲が必要。欠落応答と観測欠落を区別。
## 8. UI/API/性能
74のtimelineに親子lane、owner/entry/VC、受付・完了・解放marker、outstanding推移、期待/実測別表示。選択から仕様/RTL/波形/checkpointへjump。key別index、順序queue、期限heap、資源逆引き、stream cursor。履歴evictionで重複判定能力を失う場合unknown。予算超過partial、snapshot/profile/digestでstale。正式schema/API/DDL未確定。
## 9. 受入
合成ledgerと実RTLを区別。独立gold、実装、実行未済。DMAは将来の適用候補で今回の原文fixture照合対象外。
