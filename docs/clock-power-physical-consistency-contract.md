# クロック・電力・物理設計整合契約 v0.60（EXT-123候補）
## 1. 範囲
25/40/47とv0.58/59を補完。M3構造比較、M5 EDA証跡連携。STA/CTS/CDC/UPF解析器を置換しない。既存MVP/schema v1不変。
## 2. 型と照合範囲
PhysicalScope {snapshotId,profileId,stage,modeRef,cornerRef,powerStateRef,netlistDigest,constraintDigest,libraryDigest,parasiticDigest,toolVersion}。stage=rtl/synthesis/pre_cts/post_cts/post_route/signoff。ClockNetworkIntent {rootRef,domainRefs,topologyKind,branchRefs,gatingRefs,sinkRefs,budgetRefs,sourceRefs}。topologyKind=tree/mesh/hybrid/other/unknown。PhysicalBinding {logicalRef,physicalRefs,mappingDigest,quality,sourceRefs}。合成複製・階層flatten・rename・clock buffer挿入は多対多対応。未解決mappingはunknown。版、mode、PVT、RC、stageの適合性を義務別に照合。
## 3. Clock構造
root/generated/muxed/gated clockの周波数比、位相、source、edge、停止条件を40と照合。meshの物理接続を論理comb loopと混同しない。tree/mesh/hybridの採用意図、sink群、境界、挿入遅延、skew、transition、capacitance、fanout予算を管理。meshの複数driverは技術・位相・電気的契約とEDA証跡が必要。ICGはenable/test enable、latch/edge条件、停止中要求、再開edge、scan modeを個別評価。単純ANDをICGと同等と推定しない。gating率は削減電力と同義でない。
## 4. CDC/RDC
source/dest clockとresetのmode別関係、同期段数、stage1 fanout、reconvergence、pulse幅、Gray busの物理skew制約、async FIFO、reset解除とclock停止を照合。同期段数一致は安全証明でない。Gray送信側1bit変化と受信側skipを区別。MTBFはlibrary/周波数/活動率/解決時間の根拠必須。false pathはCDC安全の証拠でない。waiverは対象、rule、mode、版、期限、承認を固定。
## 5. SDC/STA
原文TclとEDA解決済みselectorを区別、任意Tcl実行禁止。clock定義、generated source、clock groups、IO delay、false/multicycle path、case analysis、unconstrained endpointを比較。例外の適用集合と根拠を保存し過大適用候補を検出。setup/hold/recovery/removal/gating check/min pulseを別義務。WNS/TNSの集計定義とpath groupを保存。slack>=0は該当checkの合格候補であり未解析pathを含む全体signoffではない。multicycle setup/holdの組合せはツール意味と設計意図で確認し固定式を全設計へ適用しない。
## 6. Power Domain
PowerTransitionのguard付き部分順序を47から取得。isolation/save/drain/clock stop/power off/power good/restore/reset/reopenの順序はIP固有。guard同時成立時の循環は矛盾候補、排他的guardを無条件合成しない。isolation clamp/方向/電源、retention対象とsave/restore validity、level shifter方向と電圧条件、always-on経路をUPF解決済み構造と比較。UPF宣言、実装cell、power-aware traceは別証跡。off中のX伝搬とclamp期待を区別。inflight drain/abort/retain未定義はgap候補。
## 7. 電力予算
PowerMeasurement {scopeRef,componentRef,kind,aggregation,windowRef,activityRef,value,unit,coverage,sourceRefs}。dynamic/leakage/total、平均/peak、clock tree/logic/memory/IOを区別。同一境界の排他的内訳のみ加算。Pdynamic≈alpha*C*V^2*fはalphaを0→1遷移/周期と定義した近似、glitch/internal/short-circuit/leakageは別。gating前後は同一負荷・窓・PVT・境界・測定方法、baseline>0で削減率=(base-new)/base。idle/activeを混同しない。電力×時間積分でenergy、平均電力/完了数率でenergy per transaction、完了0はunknown。
## 8. 物理設計
FloorplanBinding {instanceRef,regionRef,coordinateSystem,units,geometryRef,placementStatus,sourceRefs}。die/core/region/macro座標、DBU変換、向き、階層座標変換、keepout、blockage、pin位置、電源領域を管理。配置領域面積とcell areaを区別。inclusive/exclusiveの二重計上禁止。配線長、RC、congestion、utilization、IR drop、EM、thermalは別metric。直線距離は配線長や遅延の保証でない。floorplan変更からclock/route/timing/powerへの影響候補を逆引き。実測なしに物理達成可能と断定しない。
## 9. 判定
PhysicalFinding {scopeDigest,obligationRef,kind,status,reason,expected,observed,margin,sourceRefs,evidenceRefs,limitations}。status=pass_scoped/fail_candidate/gap_candidate/incomparable/unknown/not_run/stale。単位正規化、上限margin=limit-measured、下限margin=measured-limit。必須条件欠落はunknown、既知条件不一致はincomparable。複数cornerは個別判定し必須corner欠落を合格にしない。測定誤差区間が境界を跨ぐ場合unknown。変更前後依存閉包でstale。
## 10. UI/連携
固定階層回路図にclock/power domain、crossing、timing pathをoverlay。物理floorplanは別座標view、論理配置と混同しない。mode/corner matrix、clock sink budget、電源状態表、例外一覧、電力内訳、原文/RTL/SDC/UPF/reportへ同期。read-only adapter、元hash/行/版/警告を保存。正式schema/API/DDL未確定。
## 11. 合成例と受入
25のFmax>=800MHz、同条件750MHzならmargin=-50MHz。別cornerは比較不能。仮clock電力10mW→6mWは同条件なら40%削減、異負荷なら比較不能。仮isolation-before-off、restore-before-reopenの順序を検査。実EDA/UPF/CTS/物理解析は未実施。
