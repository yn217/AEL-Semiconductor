# Cycle精度動作契約 v0.46 (EXT-111候補)
## 1. 範囲
既存34/74、oracle-event-execution、非同期FIFO oracle、rule-1を補完。rule-1のoffset=0制限を変更せず、別TemporalContract候補で複数edgeを扱う。M3有限trace、M4 AI候補。正式schema v1不変。
## 2. 時間モデル
EventRef={domainRef,localEdge,phase,absoluteTick?}。localEdgeはdomain別0始まり連続、resetで巻き戻さない。tickは正規非負10進文字列、manifestの単位/原点固定、BigInt比較。phase=pre_sample/sampled/post_update。preはedge直前安定状態、sampledは受付判定、postはNBA後の観測契約であり任意のdelta cycleを意味しない。同tick複数domainは共通preから評価し一括commit。時刻不明は順序unknown。非同期resetとedge同tickは既存候補同様unsupported、明示契約まで優先推測禁止。
## 3. 型
TemporalContract {id,revision,profileId,scopeRef,trigger,correlation,obligation,window,resetPolicy,assumptionRefs,requirementRefs,sourceAnchorRefs}。trigger/obligationは型付きBool式と観測binding。correlation={keyRefs,ordering,epochPolicy}、key再利用はaccept ordinalで区別、同一key複数outstandingは明示順序必須。window={basis,domainRef?,min,max,unit?}。basis=local_edges/absolute_ticks/qualified_edges。min/maxは非負正規10進文字列、max=nullは上限なし。両端含む。local_edgesは同一domainのみ、差0は同edge、phase順序を別検査。qualified_edgesはtrigger後から対象edgeまでの承認済み進行条件成立数、欠落条件unknown。absolute_ticksは共通時刻のみ。異domainのcycle差は禁止。
## 4. 義務
kind=eventually_within/hold_until/forbid_until/exact_offset。eventuallyは対応するeventが窓内に一度以上、exact_offsetはmin=max。hold/forbidは開始終了phaseと終了edgeを含むか明示し、各必要観測を検査。応答の一対一消費、重複応答、順序は別義務。request提示とacceptを混同しない。trigger不成立は非適用、観測欠落はunknown。resetPolicy=abort/restart/retain/unspecified。abortは明示許可時のみaborted、restartは新epochで明示trigger、retainは継続。unspecifiedでreset介入はunknown。abortedはPASSではない。
## 5. 実行
時系列を検証→triggerごとpending生成→相関照合→窓/phase検査→終了または期限判定。窓末端の全必要phaseを観測してから期限切れfail。trace終了が期限前ならpending、欠落観測ならunknown。上限なしは有限traceの未完了だけでfailにしない。早すぎる応答は最小遅延禁止義務がある場合fail、単なるeventually義務では窓外eventを一致させない。停止clockではlocal edge期限は進まない。環境違反は別軸。triggerゼロは非適用または未観測、全体PASSにしない。
## 6. PipelineとBackpressure
固定Latency Nはacceptから対応出力validまでN local edge、出力acceptまでとは別契約。可変Latencyは[min,max]、stall除外はqualified_edgesの明示根拠が必要。valid && !readyの間はpayload/ID/valid保持を別ルールで検査。複数in-flightは独立ledger、順序保証は同ID/全体などscopeを明示。throughputとlatencyを分離。無制限stallを固定応答期限へ変換しない。
## 7. CDC
送信acceptと受信eventの対応はtransaction/sequence/epochで照合。同期段数と実時間Latencyを同一視しない。停止domainに固定cycle期限を課さない。物理metastabilityはtraceで証明しない。同期解除段数未確定の非同期FIFOはunknownを維持。
## 8. 結果・UI・性能
TemporalResult {contractRef,scopeDigest,triggerRef,matchedEventRef?,status,reason,window,observedCoverage,missingRefs,witnessRef}。status=pass/fail/pending/unknown/not_applicable/aborted/not_run/stale。必須fail優先、pending/unknown/not_runはincomplete、abortは承認済み集計規則がなければincomplete。74の期待/実測別lane、窓、stall、最初の違反edge、欠落区間を表示。既存snapshot API/Review再利用。期限heap、key別queue、streaming cursor、pending上限とcancel、超過unknown/partial。正式API/DDL/schema未確定。
## 9. 受入
合成固定Latency例は仕様fixtureではない。窓境界、早期/遅延、trace途中、欠落、同edge phase、停止clock、reset、ID再利用、重複、可変Latency、stall、異domain、巨大tickを検査。独立gold・RTL・formal未実施。
