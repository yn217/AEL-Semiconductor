# STR-03 RTL構文・信号依存関係解析（候補）
[STR-01](../traceability/spec-rtl-semantic-trace-contract.md)、[STR-02](../data-model/spec-semantic-ir-contract.md)、[13](13-sv-ingestion-contract.md)を補足。目的は仕様のguard/effect/timingに対応する実コード範囲を検索すること。合成・形式等価・CDC signoffの代替ではない。
## 1 解析境界
snapshot/profile/parserVersion/compileDigestを固定。L0原文、L1構文、L2型・symbol、L3 elaborationを区別。未解決include、macro、blackbox、構文エラーは範囲付き診断。部分解析を全体成功にしない。Windows/Linuxで原文byte spanを独立照合。
## 2 IR
Fragment={id,kind,scopeId,originalSpans,expansionSpans,processId,branchPath,analysisLevel,fingerprint}。Symbol={id,qualifiedName,definitionSpan,type,width,signed,dimensions,instanceRef}。Access={fragmentId,symbolId,mode,bitRange,indexExpr,certainty}。Process={id,kind,eventControls,resetCandidates,assignmentIds}。Dependency={id,from,to,kind,guardRefs,spanRefs,profileId,certainty,temporalBoundary}。IDはsnapshot内、永続traceとは別。from→toは情報/制御の伝播方向。
## 3 依存種別
DATA: RHS→LHS、CONTROL: 条件→代入/出力、STATE: FF旧値→次値、CLOCK/RESET: event/条件→process、PORT: actual/formal方向、PARAMETER: parameter→幅/式/generate、CALL: 引数/戻り値/副作用、MEMORY: address/data/enable→read/write。宣言と動作を分離。inout/alias/動的indexは確定不能ならmay/unknown。bit sliceは宣言方向と正規化bit位置を保持。concatは要素対応を保持。
## 4 制御・時間
if/elseは祖先guardと否定を保持、case/casez/casex/unique/priorityの意味を混同しない。4値条件はSV評価規則を保持し2値Booleanへ無条件変換禁止。blockingはprocess内順序、NBAは更新時点と旧値参照を区別。複数NBA、複数driver、latch候補は診断し単純な最後の代入へ統合しない。always_ffのeventとreset候補を記録、reset意図を自動確定しない。組合せ経路とFF境界を区別し、FF数から仕様Latencyを断定しない。
## 5 階層
definitionとinstanceを分離、profile別parameter/generate/port幅を保持。inputはactual→formal、outputはformal→actual、inoutは双方向候補。暗黙変換、符号拡張、切捨てを明示。未elaborateではinstance固有の結論を出さない。function/taskは引数方向と副作用を解析可能範囲で記録、動的dispatchはunknown。
## 6 探索
逆方向sliceは出力/状態更新からRHSとguardへ、順方向は入力から利用箇所へ。辺種別、profile、bit範囲、FF境界、深さ、件数で絞込。visitedはnode+方向+bit範囲+profile、循環は記録して停止。候補初期上限8hop/2000node/5000edge、超過時truncatedとfrontierを返し完全性を主張しない。must/may/unknownは構造依存の確度であり機能証明ではない。複数経路は根拠を保持。検索結果に直接/間接、経路、原文span、未解析範囲を添付。
## 7 例
FIFO: rd_en,empty→rd_accept (DATA)、rd_accept→rd_data代入/rd_ptr更新(CONTROL)、mem[rd_ptr]→rd_data(DATA/MEMORY)、rd_ptr旧値→rd_ptr次値(STATE)。仕様のRead受付条件はrd_accept定義と利用条件の双方を候補化。AXI: AW/W/Bのchannelを混同せず、ID/queue/arbiterの依存を追う。CDC: 送受信domainとFF境界を表示、物理安全性を推定しない。
## 8 索引と変更
symbol qualifiedName、artifact/span、read/write、edge from/to、profileの索引。snapshot単位でimmutable publish、旧索引を現行と表示しない。include/package/parameter変更は依存閉包を再解析、閉包不明なら保守的に全profile再解析。候補性能目標は03既存値を維持、計測前に達成を主張しない。
## 9 GUI
仕様確認→関連付けgroup→信号依存/逆引き。RTL原文を主表示、dockに定義・読出・書込・制御条件・階層経路をタブ分類。選択中直接線最大3本、間接経路は一覧で展開。クリックで精密spanへ移動、pin/履歴/上下比較を維持。候補・未解析・旧版を明示。AI判断は別dock。
## 10 受入候補
STR3-01 RHS/LHS、02 if/else祖先guard、03 case4値、04 blocking順序、05 NBA旧値、06 複数driver、07 latch候補、08 slice、09 concat、10 動的index、11 memory、12 input/output方向、13 inout、14 parameter幅、15 generate instance、16 macro span、17 function副作用、18 CDC境界、19 循環停止、20 探索打切り、21 解析失敗、22 依存変更再索引、23 逆引き、24 GUI精密span。独立fixtureと期待edge集合を次段で作成。全件未実行。正式schema/API/DDL・製品実装未済。
