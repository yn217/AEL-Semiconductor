# アーキテクチャ設計空間探索契約 v0.58（EXT-121候補）
## 1. 目的
48/54/v0.55を補完。RTL生成ではなくRTL着手前の構成決定を支援。M3解析モデル、M4探索支援候補。既存MVP/schema v1不変。要求性能、モデル予測、RTL実測、物理実測を別管理。
## 2. 入力型
ArchitectureStudy {id,revision,profileRef,workloadRefs,topologyRef,variableRefs,constraintRefs,objectiveRefs,modelRefs,budget,seed,sourceRefs}。DesignVariable {id,unit,type,domain,dependencyRefs}。Candidate {studyRef,bindings,topologyDigest,scopeDigest}。独立軸と派生値を分離。周波数Hz、幅bit、容量byte、時間s、電力W、面積mm2を明示しGB=10^9、GiB=2^30。未知値はnull。
## 3. Workload
WorkloadGraph {nodes,edges,shapeBindings,arrivalModel,batch,precision,scenarioRefs}。nodeは演算量、tensor shape、read/write量、依存、並列性。MACを1 operationか2 operationsか固定。Transformerのprefill/decode、batch、sequence長、KV cache、重み再利用、sparsityを別scenario。理論tensor量と実際のmemory trafficを区別。fusion/tiling/recomputeはmappingに明示。入力分布・seed・warmup・測定窓を固定。単一平均負荷でtail latencyを保証しない。
## 4. Architecture IR
ComputeUnit、MemoryLevel、Link、Queue、Arbiter、ClockDomainを階層instanceで保持。各資源の容量、service rate、port、共有競合、routing、pipeline latency/II、clock、energy modelを記述。Mapping {nodeRef,resourceRefs,tileShape,scheduleRef,placementRef,trafficRefs}。配置・分割・転送の対応を保存。モデルにない競合を無競合と仮定しない。
## 5. モデル階層
L0解析上限: link peak=width*Hz*transfersPerEdge/8、compute peak=units*opsPerUnitPerEdge*Hz。持続帯域は効率の根拠がある場合のみpeak×efficiency。直列経路の上限は各資源の最小値、共有linkは全flowの需要和を制約。roofline上限=min(computePeak, bandwidth*operationalIntensity)、対象memory levelを明示。独立重畳可能なら時間下限=max(ops/computePeak,bytes/bandwidth)、非重畳が保証される場合のみ加算。ゼロ需要の項は0、正需要で能力0は実行不能。Outstanding上限は定常状態の平均inflight/平均滞在時間に基づく近似、burstやtail保証ではない。
L1離散イベント: request/accept/complete、有限queue、credit、arbiter、backpressure、clock domainをモデル化。共通preからatomic post、同時刻順序を固定。L2 cycleモデル: pipeline/port/資源競合をcycle単位で評価。L3 RTL/EDA測定は校正根拠であり予測を実測と呼ばない。SystemC等はadapter候補、言語は未決定。
## 6. 制約・目的
HardConstraint {metricRef,operator,limit,scenarioRef,requiredFidelity}。性能下限、latency上限、面積/電力/容量上限、合法構成を独立評価。必要精度不足や未取得値はunknown。L0上限が要求未満なら同じ仮定下で除外可能、上限が要求以上でも合格ではない。面積はcell/macro/interconnect見積、電力はdynamic/leakageとactivity/PVTを明示。周波数候補はSTA達成保証でない。
## 7. 探索
有限直積はv0.55。小規模全列挙、大規模は境界・Latin hypercube等のsampling、局所探索、Bayesian optimizationを候補。乱数seed/algorithm/version/budgetを保存。枝刈りは安全なboundのみ、heuristic除外は未探索。候補評価をfidelity別にcacheしscopeDigest一致のみ再利用。失敗・timeout・unknownを分離。探索停止はbudget/全列挙/明示収束条件、最適性証明なしにglobal optimumと称さない。
## 8. Pareto
全目的をminimizeへ正規化し、AがBを全軸で悪化させず少なくとも1軸で改善するとき支配。比較は同じscenario/metric/fidelity/仮定で、全必須値が既知かつhard constraint合格の候補のみ。等値は双方保持し安定ID順。unknownはfront外の未判定集合。区間推定はAの最悪値がBの最良値以下かつ一軸厳密改善なら確実支配、それ以外は未確定。重み付きscoreは単位正規化と重みの承認を要求。探索済み集合のfrontと全空間frontを区別。
## 9. ボトルネック
資源別busy、queue occupancy、stall reason、accepted/completed rate、latency分布を収集。同時stallを単純加算しない。利用率最大だけで原因確定しない。候補資源の能力を変更した対照runで感度を比較し、別資源への律速移動も記録。相関と因果を区別。
## 10. 結果と仕様反映
StudyResult {candidateRef,scopeDigest,modelVersion,fidelity,metricValues,uncertainty,constraintResults,traceRefs,bottleneckRefs,status}。status=complete/partial/error/not_run/stale。ArchitectureDecisionは既存DesignDecisionを利用し、選択候補、却下案、tradeoff、仮定、根拠、未確認事項を保存。承認前に仕様正本を変更しない。選択構成からparameter、性能予算、interface、検証義務をproposal生成。UIはPareto散布図、構成matrix、階層資源heatmap、timeline、比較表。正式schema/API/DDL未確定。
## 11. 合成例
256bit×1GHz=32GB/s peak、50%受理で16GB/s（48の仮例）。仮AI演算器4TOPS、memory 32GB/s、強度64op/byteならroofline 2.048TOPS。帯域を64GB/sへ変更すると上限4TOPS。実チップ性能ではない。合成計算とParetoのみ簡易確認、実モデル/EDA未実施。
