# v0.89 IP間仕様矛盾検出（EXT-106候補）
## 1. 範囲
39章の接続契約を複数IP・複数channel・階層・構成に拡張する。仕様同士の矛盾、RTL接続不一致、検証不足を別判定。M3候補、AI補助M4。M0–M2と正式schema/API/DDL不変。RTL事実を未定義仕様の正本にしない。
## 2. 論理型
ContractScope {snapshot,profile,instanceRefs,modeRefs,clockRelations,resetRelations,environmentRefs}。
InterfaceClause {id,endpointRef,kind,signalSlices,event,phase,predicate,traceConstraint,sourceAnchors,reviewState}。kind=assumption/guarantee/prohibition/obligation。
ConnectionContract {id,producerRef,consumerRef,forwardMappings,reverseMappings,adapterRef,channelRefs,scopeRef}。
CompatibilityFinding {id,scopeRef,clauseRefs,connectionRefs,kind,status,reasonPaths,witnessRef,proofRef,frontierRefs,obligationRefs}。
stable ID、instance、profile、bit slice、規格版を固定。異なる構成を混合しない。
## 3. 判定
構造: direction、幅、signedness、bit/byte順、slice重複/欠落、tie-off、driver、domain、modport。幅一致のみで互換としない。
意味: 同一観測時点に写像した環境E、producer保証G、consumer仮定Aに対し E∧G∧¬A を反例探索。逆方向のready/response/creditも独立検査。E∧Gの充足性と仮定の実現可能性を先に確認し、空集合による見かけの互換を排除。非決定的・時間的契約は許容trace集合の包含を検査。SATは矛盾候補、到達可能な証跡で確定。UNSATはscope/bound/仮定内の証明のみ。未定義、未対応構文、timeout、blackboxはunknown。仮定が相互依存する場合は循環論証を禁止し、初期条件と帰納的不変条件または独立環境根拠を要求。
## 4. 検査マトリクス
|分類|検査内容|
|---|---|
|Handshake|受付edge、valid保持、stall中payload安定、ready依存、拒否時副作用|
|Transaction|ID scope、ordering、burst、LAST、response、outstanding、abort、retry|
|Data|幅、符号、byte enable、endianness、packing、alignment、address範囲|
|Clock/Reset|同期/非同期、CDC変換、reset極性、解除順、片側reset、停止再開|
|Power|isolation、retention、電源OFF時の許容信号、復帰順序|
|Timing|latency起点/終点、cycle単位、clock比、throughput、timeout|
|Resource|credit単位、初期値、最大数、返却、buffer、共有資源所有権|
|Progress|wait-for循環、starvation、fairness、livelock、deadlock|
|Error|error伝搬、未対応request、poison、部分完了、割込み|
## 5. Adapter契約
幅変換・CDC・protocol bridge・clock ratio変換は明示した入力/出力trace関係、buffer容量、順序、reset/flush、部分転送、error、latencyを要求。変換前後のtransaction ID対応と分割/結合を保持。単位変換だけでcycleを比較しない。異なるclockはedge対応または時間区間を明示。非同期FIFOの局所受付と遠端観測を同時刻と仮定しない。
## 6. 複数IP合成
階層境界を通る保証・仮定の依存graphを構築し、接続単位と共有資源単位の両方を検査。pairwise互換でも全体互換とは限らない。SCCごとに共同状態・初期token・resource conservation・到達性を評価。wait-for cycleはdeadlock候補であり、全遷移停止と到達性、外部進行可能性を確認するまで確定しない。fairnessは明示仮定。有限boundで反例なしを無限進行保証としない。探索打切りfrontierを保持。
## 7. 具体例
- Ready/Valid: producerがvalid提示のみで完了、consumerはvalid&&readyで受付ならstall時に不一致。payload保持と受付回数を別義務にする。
- FIFO→DMA: Full時同時read/writeを許可するか、readyがpre/postどちらの状態を示すかを照合。DEPTH=8の旧readのみ受付と両受付を混同しない。
- AXI: AW/Wの独立性、W owner、IDとresponseの対応、outstanding制限を採用規格版/profileに従い検査。AXI4とAXI3のW ID規約を混用しない。AXI Liteへburst義務を強制しない。
- NoC: 初期credit=4を送信側がflit単位、受信側がpacket単位と解釈する場合は変換契約なしに互換不可。creditの消費/返却/同時更新、reset後の再同期を別義務にする。
- Cache/DMA: coherency、flush完了、write visibility、orderingの保証が未記載ならunknown。非coherent構成では明示したsoftware管理契約を要求。
## 8. 検証義務
矛盾候補から刺激、期待、観測点、反例trace、関係IP、仮定を生成。境界、同時イベント、複数channel、reset、stall、資源枯渇を含める。Checkerは独立Oracleで確認。仕様欠落は質問候補であり自動補完しない。検証未実行、証明範囲外、waiver、AI判断、承認を別状態にする。
## 9. 増分・GUI
EXT-103の旧新graphとscope依存を再利用。変更端点からadapter、共有資源、SCC、上位/下位契約へ伝搬。未解決境界を残し、完全再計算と一致を検査。cache keyはsnapshot/profile/instance/contract/adapter/engine/assumption digest。旧lease拒否、staging原子的公開。
既存左右比較と関連線を維持し、両端仕様、RTL接続、SVA、検証パタン、反例を選択同期。関連線は実anchorに接続し、未解決は明示。AI判断右/下ドックで追加質問。回路図は元階層・配置を維持。UI全面刷新なし。
## 10. API・性能候補
interfaceConsistency.preview/queryFinding/getWitness/getProof/getFrontier/planObligations。100/1000/10000接続、複数profile、共有資源SCCで時間/RSS/増分一致/未解析率/UI応答を測定。性能未計測。
## 11. 受入（未実行）
AT-106-01 同名別instance、02 slice欠落、03 重複driver、04 signedness、05 byte順、06 adapter欠落、07 stall保持、08 受付edge、09 reverse ready、10 ID scope、11 AW/W独立、12 AXI版差、13 outstanding、14 reset極性、15 片側reset、16 CDC観測差、17 clock単位、18 power isolation、19 latency起点、20 credit単位、21 credit同時更新、22 共有資源三者競合、23 wait-for循環非確定、24 到達不能反例、25 fairness未定義、26 空保証集合、27 循環仮定、28 bounded証明、29 blackbox、30 profile差、31 FIFO同時受付、32 coherency未定義、33 旧証跡失効、34 増分/全体一致、35 旧lease、36 関連線anchor、37 AI判断分離、38 大規模性能。
正式schema/API/DDL、製品実装、実RTL/SMT/EDA、受入試験は未実施。
