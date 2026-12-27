# 大規模グラフ高速探索・部分経路索引契約 v0.80（EXT-147候補）

## 1. 目的・範囲
02/20/28/71/75/89/92/96、v0.42/45/51/76/78/79を補完。半導体SoCの数百万規模候補の信号/接続/依存graph、仕様・RTL・検証パタン・証跡間の多対多トレースに対して、必要な範囲を高速に探索する。対象bit/slice、instance、profile、edge方向・種別、FF/CDC境界、条件、根拠と探索品質を失わない。MVPのTraceBar/比較操作とschema v1を変更せず、M3に高速索引・探索の拡張を置く。M4のAIは経路の説明や候補生成を担当し、存在証明を代用しない。物理回路図の配置/配線・描画規則は既存図ツールと別であり、graphをフローチャート化して置き換えない。

## 2. グラフの種類・同一性
GraphSnapshot {id,snapshotId,profileId,layerDigest,graphDigest,normalizerVersion,adapterVersion,coverageRefs,nodeInventoryRef,edgeInventoryRef,partitionRefs,quality}。
GraphNodeKey=(graphKind,layer,canonicalEntityRef,instanceRef?,fieldRef?,resourceIdentity?,domainRef?,selectionKind)。snapshot/profileはGraphSnapshotで固定。graphKind=trace/structure/dataflow/hierarchy/analysis_dependency。正本stable IDと解析IDは89/79に従い区別。同名signal、定義共有のinstance、packed/unpacked index、同じIPの異構成を統合しない。
GraphEdge {edgeId,fromKey,toKey,kind,layer,sourceAnchorRefs,traceRef?,role?,reviewState?,resolutionState,certainty,guardRefs,bitTransformRef?,boundary,eventRelationRef?,coverageRef,provenanceRefs}。kind=data/control/connect/clock/reset/hierarchy_parent/trace_requirement_rtl/trace_requirement_pattern/trace_pattern_checker/trace_checker_evidence/analysis_dep等。方向はdataflowのsource→load、hierarchyの明示定義、traceの正規関係方向を保持する。逆探索は同じedgeを逆に辿るだけ、正式な逆関係を新規登録しない。並行する別edgeIdは統合せず、同一端点の別role/条件/bitMappingを保持。
certainty=exact/conservative/unknown、boundary=comb/sequential/cdc/unknown/none。source map、品質、版、edge条件を保存。L1構文しか得られていない範囲はL3接続完全性を仮定しない。参照未解決edgeを捏造せず、frontierとして対象node/探索scopeへ関連付ける。設計依存循環は許容し、階層包含の循環は89/92の診断対象。異なるレイヤの横断は許可されたtyped relationだけを用い、類似名・AI推定で暗黙リンクしない。

## 3. Query・結果
GraphQuery {graphSnapshotRef,snapshotId,profileId,roots[],targets?,mode,direction,allowedEdgeKinds,allowedLayers,reviewFilter,certaintyPolicy,bitSelection?,pathPolicyRef,stopAtSequential,stopAtCdc,maxSequentialCrossings?,maxDepth?,nodeBudget,edgeBudget,stateBudget,outputBudget,timeBudgetMs,cursor?,selectionToken}。
mode=neighbors/reachable_set/path_exists/shortest_witness/impact_closure/bit_lineage。direction=forward/reverse（両方向nearbyは方向別探索を合成し、forward→reverseの任意混在は明示policyのみ）。pathPolicy {allowedTransitions,guardMode,phaseRelation,allowedBoundaries,allowedScope,requireNonemptyPath,orderMetric}。shortest_witnessは既定hop数最短。同一endpointを通る異種状態・cycle数を区別。全経路列挙は指数増加するため既定で提供しない（必要時に予算付き別mode）。存在確認と経路集合は異なる完了要件。
GraphSearchState {nodeKey,normalizedSelection?,policyState,certaintyClass,domainPhaseRef?,remainingBoundaryBudget?,predicateContextRef?,depth,predecessorRef}。
GraphSearchResult {queryDigest,graphDigest,snapshotId,profileId,selectionToken,status,matchingNodeRefs,matchingEdgeRefs,witnessRefs,boundaryStopRefs,unresolvedFrontierRefs,scannedNodeCount,scannedEdgeCount,scannedStateCount,knownResultCount,totalCount?,cursor?,coverage,limitations}。status=exact_path/possible_path/no_path_scoped/complete_set/partial/unknown/error/stale/canceled。exact_pathは登録済み構造上の確定経路、実時間伝搬・論理到達性・値等価の証明ではない。possible_pathは保守的なmappingや境界・条件未確認を含む。no_path_scopedは定義されたscopeでの不在、探索完了・必要なgraph完全性と型/条件判定を要求。maxDepth限定ではその距離内の不在しか主張しない。結果件数0でもpartial/unknownを不在にしない。

## 4. 物理索引・メモリ（実装候補）
1. immutable graph世代ごとにdense node ordinalを採番し、正本ID↔ordinal辞書を保持。ordinalを別snapshotの永続IDとして使用しない。edgeはforward adjacencyとreverse adjacencyを両方作り、source/targetの両方向を同一edgeIdへ紐付け。CSR型offset配列・compact edge index配列・edge metadata column/辞書（kind/guard/anchor/quality）を候補とし、VとEに対しO(V+E)の基礎格納を目標。node/edgeが32bit index上限を超える場合は64bitまたは分割を用い、overflowを禁止。
2. stage/layer/kind/profile/instance partition別の隣接offset・role/review/qualityのbitmap又は疎集合索引を用意。頻出predicate集合はbitmap intersection候補、密度の低い場合はsorted sparse list。無条件で全node×kindのdense bitsetを生成しない。bitMappingはsegment区間索引で部分slice交差を判定。巨大256/512/1024bit等busを1bitずつnode化しない。小規模bit-level参照oracleは別。
3. IP/階層partitionはlocal adjacencyを保持し、跨ぎendpointのboundary indexを用いる。partition summaryはinterface間の条件/bit/境界付き到達の**過大近似候補**として利用し、偽陽性は実edgeへ展開して検査。完全・保守的である根拠がないsummaryで枝を排除しない。外部IPがbody不明ならunknown境界。summary経路を物理配線や正式traceとして作成しない。
4. 参照・anchor/span等の検索は28の一次索引を流用。生成graph/partition/bitmapは再構築可能な派生データ・ローカル既定。外部DBや特定製品を前提とせず技術スパイクで選択。メモリ上限時はmmap/ページ単位読取/共有immutable chunk等を比較候補とし、一時メモリ抑制と初回読み込みを計測。

## 5. 探索アルゴリズム
### 5.1 基準BFS/DFS
近傍集合、無重み最短経路は決定論的BFS、順はstable node/edge keyで固定。影響閉包はDFS/BFS可、結果集合を正規ソート。nodeだけのvisitedで安全なのはedge許可や到達条件がnodeのみで決まり追加状態がない場合に限る。bit選択、方向、policy automaton、条件/時点、境界回数、非空path要件を有する探索はproduct state keyを用いる。深さ・残予算・certaintyなどを無視した枝併合は、探索上の支配関係が証明できるときのみ許容。例えば同一signalのbit0到達をbit7到達と見なさない。確定経路と可能経路を同じvisitedで潰さない。循環検出は状態keyと予算で停止し、循環edgeを元graphから削除しない。非空の自己帰還を探す場合は初期状態との再訪を許容判定する。
### 5.2 双方向探索
固定source/targetのunweighted path_exists/shortest_witnessに対し両側frontierが小さい側を展開するbidirectional BFSを候補とする。reverse adjacencyのedge許可、bit逆写像、policy逆遷移が正しく計算できることを前提とし、合流は同一nodeだけでなくselectionの交差、policy状態・時点・境界予算・条件相容性を確認。任意の最初の交点を最短とする実装は禁止。双方の確定depth lower boundで未探索のより短い候補がないことを確認する。対応しないqueryは単方向BFSへfall back。探索済みscopeで同じ最短hop数の別witnessは許容、UIの安定witness選択が必要なら決定順固定とtie-breakを検証する。
### 5.3 SCC/推移閉包
Tarjan/Kosaraju等で有向graphの強連結成分を計算し、condensation DAGで粗い経路候補・循環表示・影響範囲計算を高速化。SCCは対象edge種別/方向/境界/確実性を固定した投影で計算（確定と可能を区別）。bit/guard/FF境界が異なるSCCをnode同値としない。SCCでの到達は元edgeへ復元し、query制約を再検証。過大近似投影における不在は、全対象edgeの包含を確認した場合にだけpruneに使用。全node対の推移閉包は原則生成しない。頻出root/top/partitionに限定した圧縮到達集合・DAG memoを候補とし、cache sizeを予算管理。
### 5.4 路線型・条件
role sequence/edge kindの許可を有限状態automaton等で表し、仕様→RTL→関連Checker→証跡を辿るなどの対象経路だけを列挙。候補・未承認・staleの混入をfilter policyに従い制御。構造pathがあってもMUX guardの連言・合法条件・時系列成立は別。guardの型/適用が不明ならunknown/possible、全経路条件SAT等はv0.45/65/78に委譲。構造のFF越え数をそのままcycle latencyとしない。clock/resetをdataへ混入させず、CDC境界を明示して既定停止。許可して展開しても同期安全性はCDC/RDC検証と別。
### 5.5 予算・cursor
nodeBudgetは受理した一意node、edgeBudgetは走査したedge（候補除外も含む）、stateBudgetはproduct state、outputBudgetは返却量、timeBudgetはwall timeを別定義。いずれか超過はpartial、終了時の未展開状態を保持。巨大fanoutを一括ロードせず、adjacency内のoffsetをcursorで保持し再開。depthはquery範囲制約、time/node/edge budgetの停止とは区別。cursorはsnapshot/profile/graphDigest/queryDigest/partition/engine版/権限で拘束、旧snapshotに転用禁止。frontier、visited、state predecessor、隣接offset、結果の一意keyを再開に必要な範囲で保持し、ページの境界で循環やedge欠落が発生しない。outputBudgetのみのページングでも探索結果の全体countを未知ならnull。完了宣言は必要frontier消化かmodeの終了根拠成立時のみ。取消・選択変更の後着結果はtokenで排除。

## 6. Bit/slice伝搬
正規化offset（packed LSB基準）と宣言indexの逆変換はv0.51/89を使用。閉区間又は半開区間を混在させず、内部は半開区間 [lo,hi) を候補とする。segment source=[s,s+n), target=[t,t+n)、正順/逆順を保持。forwardの入力選択との交差を[a,b)とすると、順方向は[t+a-s,t+b-s)、逆順は[t+s+n-b,t+s+n-a)。reverse traversalはsource/targetの役割を入替え同じ交差/反転変換。連結・分割・replicateは複数segmentを保持し、一対多を失わない。途中sliceの削除・truncation、zero/sign extensionの由来は明示。算術・dynamic selectは一般依存として保守的範囲を返し、等価copyを主張しない。
集合は非重複区間へ正規化して圧縮可能だが、guard/provenance/certainty/phase/boundary条件が異なる区間は無条件結合しない。検査に必要な到達可否のstate dominanceと、全witness表示の由来保持を分離。queryのbit-selectionと合わないedgeは除外、未知幅・非対応mappingは可能性または未探索として保持，不在へ変換しない。小規模bit-level oracleと区間探索の宛先集合/順逆/分割/反復/境界結果を比較してから最適化を有効化。

## 7. 証拠・無効化
PathWitness {queryRef,graphDigest,pathEdgeRefs,stateSequence,selectionTransitions,guardRefs,eventRelations,boundaryRefs,sourceAnchorRefs,certainty,validationStatus}。各edgeが同一snapshot/profile内に存在し、向き、種別、scope、slice交差、許可境界、条件、path policyに整合するか独立検査。graph経路の存在だけでformal witness/実行traceとしない。v0.42/78のforbid_dependencyへの入力は検査対象scopeとgraph品質が整合する確定禁止経路、又は完全scope内の不在を区別。可能経路単独はunknown。既知の確定違反は部分探索でも保持。
v0.79のgraph生成世代・index差分を利用し、変更partition→forward/reverse境界→依存summary/query cacheの影響閉包を再評価。edge追加は過去の不在結果・最短経路を変え得る。edge削除は過去の経路witnessを無効にし得る。旧新辺と負のquery範囲を両方保持し、影響範囲を完全に証明できない場合はgraph全体のcacheを無効化。cache keyはgraphDigest/snapshot/profile/query制約/engine/権限。肯定/不在/partialを混在させない。旧snapshotは歴史として閲覧可、現行graphに古いordinal/path/anchorを転用しない。

## 8. GUI・API
選択した仕様文・RTL expression・bit slice・検証パタンから近傍を表示し、上流/下流、data/control/clock/reset、直接/間接、instance/profile、FF/CDC、確実性・レビュー状態をfilter。Graph canvasは必要部分だけ展開、初期は71のdepth=1・nodeBudget=100候補を維持。循環・共有Checker/hubは折畳と個別展開で可視化。原文への双方向ジャンプ、edge選択で両端spanとbit変換/guard、unknown/停止/未探索理由を表示。グラフの表ビューに同等操作。固定階層回路図を使う場合は表示済み配線のみ補助強調し、架空接続や制御線を描かない。全線常時表示・点滅を避ける。
候補Graph APIは20/71/75のsnapshot/profile/cursor/selectionTokenを拡張するが正式endpoint・DDLは別レビュー。Core側で探索・ページングし、巨大graphをbrowserへ全送信しない。表示filterと証明scope/検査分母を分離。ユーザーが明示展開するまでFF/CDC境界で止める既定と、検査ruleによるscope指定を別にする。

## 9. 実装段階・ベンチマーク
Phase A: 基準BFS/逆索引、bit区間伝搬・quality/cursor・witness検査を優先。Phase B: compact adjacency/bitmap/partition indexとSCC、双方向探索（安全なqueryのみ）。Phase C: 更新差分・頻出root cache/summaryとviewer lazy render。各段階で基準探索の同値検査を通過してから有効化し、不一致なら該当最適化をdisable。
規模候補は10k要求/50kリンク/100万RTL行（28/96）と生成graph 10万/100万node、100万/1000万edge相当のstress。node数とedge数は別報告、実 SoC由来と合成stressを区別。ものさし: index構築・初回読込、root近傍、path_exists、shortest witness、1000近傍/大fanout、depth別前後追跡、bit変換、取消/再開、変更後cache・summary無効化。p50/p95/max、peak RSS、index bytes/node/edge、走査node/edge/state数、転送量、partial率、cache hit、全探索との同値・経路検証失敗数。cold/warm・30回/条件、Windows/Linuxローカル環境と版を固定。既存28の検索p95<=250ms、選択同期p95<=150msは維持し、新しいgraph queryの時間/メモリ目標は実測後に決める。予算で短縮しても完了率を隠さない。

## 10. 受入・境界
GFAST-X01〜08: forward/reverse、並行edge、循環/自己帰還、同名別instance、role/kind、境界、確定/可能・不完全graph、最大depth。
GFAST-X09〜16: 逆順・連結・部分slice・反復、区間stateの区別、単方向/双方向最短、SCC投影、summary過大近似、guardの非混同、cursor中断再開。
GFAST-X17〜24: 大fanoutの走査予算、旧cursor/selection token、追加/削除edge後の不在cache失効、全量/増分同値、原文witness、stress性能、実GUI。
合成参照試験は小規模正規化graphの構造BFS/FF・CDC境界、確定/可能、区間写像と独立bit-level到達集合、単純無制約graphの双方向探索、cacheゲートに限定。実RTL解析・guard SAT/CDC解析、CSR索引・SCC summary最適化・永続cursor・実機性能・API/DB/GUIは未実施。固定vectorに加え決定論的seedの小規模有向graph100件とbit segment graph100件で基準探索との差分比較を行う。これは統計的・網羅的な性能証明ではない。正式schema/DDL/APIは別レビュー。
