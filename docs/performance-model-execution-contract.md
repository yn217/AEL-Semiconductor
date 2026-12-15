# 性能・帯域・Latencyモデル実行契約 v0.59（EXT-122候補）
## 1. 範囲
48、v0.46、v0.58を補完。L1離散イベント/L2 cycleモデルの実行意味を定義。RTL生成不要。M3候補、schema v1とMVP順序は不変。
## 2. 実行入力
PerformanceRun {id,studyRef,candidateRef,modelDigest,workloadDigest,clockPlanRef,initialStateRef,seed,window,stopPolicy,limits,adapterVersion}。ResourceModel {instanceRef,kind,domainRef,capacity,servicePolicy,latency,initiationInterval,ports,dependencyRefs}。単位と精度を固定。未定義値はunknown、無限容量や0へ置換禁止。乱数streamを資源/用途別に固定し実行順による変化を防ぐ。
## 3. 時間と実行順
共通tickは非負整数文字列、BigInt。周波数から周期への変換は有理数で行い共通時間格子を構成、格子上限超過はunsupportedまたは明示誤差付き近似。異domain cycle直接加算禁止。イベントheapはtick順、同tickを一括取得し共通pre→受付/競合解決→atomic commit→post観測。安定ID順は再現性用で優先順位の代替にしない。組合せready依存は明示DAG順、循環は診断し任意反復で解決しない。非同期reset同tickはv0.46同様未対応。停止clockのedgeを生成しない。L1のidle skipは観測・期限・状態遷移を飛ばさない場合のみ。
## 4. 資源動作
FIFO: pre occupancy、受理enqueue/dequeue、post=pre+enq-deq。full時同時popによるpush許可は個別policy、empty bypassも別policy。容量超過禁止。Pipeline: latencyとIIを独立、stage容量、stall propagation、output保持、flush、inflight identityを定義。固定latencyはstallなし等の前提を明記。Arbiter: request eligibility、grant、accept、lock、RR更新eventを区別。grantのみで消費しない。Link: beat幅、payload/overhead、転送edge、方向、共有帯域、credit往復を定義。credit返却同edge再利用は個別契約。全資源の受理と完了をtransaction ledgerへ記録。
## 5. Memory/NoC
MemoryModel {channels,banks,rowMapping,queueDepth,scheduler,serviceTiming,refreshPolicy,readWriteTurnaround,burstBytes,sourceRefs}。L1固定/分布遅延は近似と表示。DRAM詳細はrow hit/miss/conflict、bank並列、command/data bus、tRCD/tRP/tRAS/tCCD等の制約とrefreshをadapterで表現。未指定timingを0にしない。Cacheはline/tag/置換/write policy/MSHR/merge/refill/evictionを区別、hit率入力モデルと実address traceモデルを分離。NoCはroute/hop/VC/buffer/credit/link serialization/arbitrationを表現。経路共有の競合を独立link帯域の単純和で評価しない。外部DRAM/NoC simulatorはadapter候補で特定製品未採用。
## 6. 負荷と停止
open-loop到着とclosed-loop outstanding制限を区別。生成予定時刻、提示、受理、完了を記録。提示前queue待ちもend-to-end latencyへ含める場合は明示。warmup後の状態を保持しcounterのみ窓で集計。窓[start,end)の完了帯域とaccept cohortのlatencyを分離。cohortは窓内acceptを対象としdrain期限まで追跡、未完了をcensoredとして別計数。drain中の新規負荷停止は別scenario条件。停止理由=window_end/drained/budget/timeout/error/cancel。未完了を成功扱いしない。
## 7. 指標
payload bandwidth=窓内受理または完了payload byte/窓秒（event基準明示）、wire bandwidthは別。throughput=完了数/秒。latency=対応end tick-start tick、負値拒否。平均はsum/n、最大、nearest-rank percentile=sorted[ceil(p*n)-1] (0<p<=1)、n=0はnull。censoredを除いたpercentileは完了subsetと明記し全体保証に使わない。occupancy時間平均=積分/窓長、busy率=busy時間/観測可能時間、stallは複数理由のunionと個別時間を保存。Littleの法則L=lambda*Wは安定定常・同一境界・同一母集団でのみ診断。固定N outstanding、固定L秒の理想上限N/L、payload BならN*B/L、link上限とmin。tail latency保証ではない。
## 8. 校正
CalibrationRecord {modelRef,rtlEvidenceRef,scopeDigest,metricRef,predicted,measured,error,fitDatasetRef,validationDatasetRef,reviewRef}。同一workload/窓/clock/受付完了基準で比較。絶対誤差、実測非0時のみ相対誤差。fitと独立validationを分離、閾値はmetric別承認。外挿領域を明示。校正後はmodelDigest変更、旧予測stale。実測のないモデルをvalidatedとしない。
## 9. 結果とUI
PerformanceResult {runRef,scopeDigest,status,stopReason,metrics,counts,resourceStats,traceRefs,limitations}。status=complete/partial/error/not_run/stale、要求判定は別pass/fail/unknown。traceはtick/domain/edge/phase/resource/transaction/event/reasonを保存。階層資源別帯域、queue occupancy、latency histogram/CDF、stall timeline、予測対実測を同期。大規模traceはchunk/streaming集計、正確percentileが困難なら誤差付き近似を明示。checkpointはheap/state/PRNG/counter/digestを保存し再開同等性を試験。正式schema/API/DDL未確定。
## 10. 合成fixture
256bit×1GHz link=32GB/s。64byte transaction、平均滞在100ns、outstanding 8なら理想5.12GB/s、64なら40.96GB/sだがlink上限32GB/s。実測ではない。FIFO pre-full拒否と同edge再利用policyを別fixture化。性能エンジン実装・RTL校正未実施。
