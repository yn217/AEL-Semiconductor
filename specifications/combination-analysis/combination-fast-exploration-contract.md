# 組合せ検証・高次動作探索高速化契約 v0.81（EXT-148候補）

## 1. 目的・範囲
24/33〜36/90/91/96、v0.29〜33/63〜66/74/78/79/80を補完。条件の直積、同時動作、資源/transaction同一性、複数Cycle順序の組合せ爆発を抑制し、既知仕様に対する検証漏れ・期待未定義・矛盾の発見を高速化する。M2の手動有限列挙と既存schema/APIは変更しない。M3で Coreが決定論的探索・制約付き枝刈り・範囲集計、M4でAIの抽出/独立反証。AI出力件数や探索の早期停止を網羅完了にしない。速度向上のために保留/除外/未探索をPASSへ変換しない。未知要求・無限時間・未対応CDC/4-stateの完全性を保証しない。

## 2. 探索単位と計画
ExplorationPlanの既存契約を再利用し、候補のPerformancePlan {planRef,revision,scopeDigest,partitionDigest,operationCatalogDigest,obligationInventoryDigest,assumptionDigest,quantifier,bounds,modelDigest,engineRegistryDigest,enumerationMode,obligationFamilies,optimizationPolicy,resourceBudget,approvalRef}を追加する。
SpaceSegment {familyKey,prefixKey,ordinalStart,ordinalEnd,axesDigest,rawCardinality?,state,proofRef?,representedClassRef?,reason}。ordinalは非負任意精度整数の10進文字列、半開範囲[start,end)。familyKeyにsnapshot/profile/対象義務/同時多重集合・方向順序・部分順序・介入等の骨格族を識別。異なる族が同じ実caseを参照する場合も発見由来と一意targetKeyを保持し、件数と総義務を二重計上しない。Occurrence、phase、resource identity、transaction(epoch/acceptOrdinal)、初期/観測状態、時間窓、量化はv0.29/32/46/64を引継ぐ。
ExplorationMode=explicit_enumeration / symbolic_gap_search / bounded_sequence / prioritized_sampling。modeは到達性・適用性・期待の正当性・検証実行の評価軸とは別。symbolic_gap_searchは全case生成無しに条件集合を比較するが、定義済みscopeの義務に対する結果。samplingやpairwiseは発見効率のためであり網羅性証明ではない。
ReductionCertificate {id,kind,planDigest,originalScopeRef,coveredOrPrunedSegmentRefs,representativeRefs,assumptionRefs,modelRef,bounds,proofArtifactRefs,proofValidationRefs,scopeMatchStatus,limitations,decisionRef}。kind=prefix_unsat / equivalent_partition / symmetry / state_bisimulation_scoped / partial_order / checkpoint_subsumption。見積り削減、実際実行削減、証明済み削減を別表示。承認済み除外はv0.65/waiver規約に従い、ReductionCertificateだけで義務を廃止しない。

## 3. 直積の遅延生成・分割
### 3.1 混合基数index
承認済み有限軸 A_i の要素順を安定IDで固定。radix r_i=|A_i|。生件数 N=∏r_i（軸が空なら0、軸0の単位積1を扱うのは明示scopeの場合のみ）。ordinalをBigInt等でrank/unrankし、右端軸を最速とする。prefixのindex pを残り基数積m倍した半開範囲[p*m,(p+1)*m)へ写像。suffixを実体化せず件数と分割範囲を計算。n同時k多重集合はv0.32の非減少index列・組合せ数、方向付き列はn^k。phase/資源/時間/同一性展開により件数は変わる。可変radixのtreeは各子の厳密な件数が確定している場合のみordinal skipを許可。未確定ならfrontierで表し総数null。整数型のoverflowやJSON number丸めを禁止。
### 3.2 Prefix分割・parallel work
各workerへ互いに素のprefixまたはordinal範囲を割当（正規target identityを前提）。大きな範囲は子範囲へ分割、所有元範囲は同時にactiveであってはならない。子の和集合が親と一致することと重複/欠落検査を同一transactionで行う。巨大な空間のWorkItemを事前に全登録しない。prefix単位の探索、case発行、結果に個別cursorを持つ。複数義務で同じcaseを共有する場合は評価入力digestと必要checkpointのrole差を保持。キャッシュhitによって各義務の未確認部分が消えない。

## 4. 制約付き枝刈り・solver
承認済み環境E、合法定義領域D、prefix P、残り選択の制約Qを固定。prefixの成立不能 E∧D∧P が同一モデル・仮定・型・scopeでUNSATなら、全子がPへ単調に制約を追加する限り子孫も不成立。proofScope/前提の充足性を最初に確認し、矛盾する環境で全域を刈らない。確認済みprefix UNSATをproof候補として範囲に結び付ける。SATは子が存在する候補であり全子合法とは限らない。timeout/unknown/unsupported/未承認仮定で枝刈りしない。非単調な後続仮定、構成変更、時間/リセットの再設定にUNSATを無断拡張しない。
禁止入力ケースを除外して「仕様の拒否/エラーが確認不要」としてはならない。物理的に提示可能な刺激集合、設計が受理可能な条件、環境で禁止されたものを分離。拒否/例外の義務は別familyで必須探索。RTL由来の制約や到達不能だけで仕様の義務を消さない。条件SAT/到達性/Checker検出力を分離。
SMT/SAT adapterは91に従い、同一型付き共通式をpush/pop又はassumption literalで共有し、各prefix条件と義務を追加して呼出。複数workerのsolver contextは独立し前提を漏らさない。UNSAT coreやnogoodを再利用する場合は使用した仮定subset・導出・engine/モデルdigestを保持し、coreが最小とは仮定しない。別構成・別bound・異なるX/Z意味に流用しない。増分solverと毎回構築の判定を基準対照し、witnessの型・条件と独立検証（v0.65/78）を保持。外部solver未対応・証明未確認なら限定報告に留める。
安い決定論チェック（型/membership/既知区間の空域/部分割当の矛盾）→solver→時系列reachabilityの順に高コスト処理を選択するが、必要な検査を省略する条件にはしない。

## 5. 代表化・等価関係の安全条件
### 5.1 条件分割
v0.32の境界前後・整数ordinal区間・比較定数を初期分割。複数変数・算術・bitmask・幅/符号・overflowでは単変量分割だけで述語均一性を仮定しない。対象義務の適用/期待/観測/副作用/時点/型・資源/transaction identity/遷移集合に関して全memberが同じ意味になることを検査し、必要に応じcounterexample-guided refinementで分割を追加。代表値1点で同じ結果が得られただけでは分割同値ではない。分割の穴/重複・非空性を検証。旧分割を変更時に無断で同一keyへ置換しない。
### 5.2 対称性
対称性削減は、指定profileにおいて明示された資源交換写像が合法領域、初期状態、遷移、優先順位、例外、全対象observable/義務、観測対応を保存することが前提。bank/VC/port番号が違うだけで対称としない。固定priority・bank配置・アドレス範囲・reset差・例外VC・instance parameterに特別扱いがあれば統合不可。方向付きA→BとB→Aまたは同一/異transaction、同じ動作の再発生を単純sortで消さない。代表caseを選んでも元case範囲、写像、反例の逆展開を保存し、条件置換後のwitnessを検証。
### 5.3 時系列のprefix共有・状態併合
v0.64の共通pre→atomic post、pending obligation、acceptOrdinal/epochを使用。同じ状態へ到達する複数prefixの未来展開を共有する場合のStateKey=(完全な義務依存状態, 残りbound, pending temporal monitors, history/coverage state, sourceModel, assumptionDigest, domain/phase, resource & transaction identity)。occupancyのみ一致してもdata順序、pointer、前サイクル受付、保留応答、reset epochが違えば別状態。対象義務の未来に関する射影が保存されると検証済みの場合だけ縮約可能。history依存の検証や特定の刺激列を必要とする義務を状態の個数へ置換しない。計画は代表prefix、元prefix数（正確に数えられる場合のみ）、再構成witness、未処理範囲を保持。prefix共有は同じ計算の省略であり、全入力列の実シミュレーションではない。
### 5.4 Partial-order reduction
独立動作候補はv0.80の資源依存graphで絞る。共有資源、制御依存、同時edgeの優先、時系列/公平性/timeout、reset/error介入、相互enable/disable、観測順序に影響しないことを同一scopeで確認する。交換前後の遷移・最終状態・必要な中間観測/義務を保存する場合に限り、部分順序の同値classで代表順序を探索。2動作の独立性テストだけで三つ組や任意時系列の安全性としない。周期・時刻・実行中イベントの状態を無断で忘れない。cycle proviso、liveness等の適用範囲が未対応なら有限safety/指定bound限定、不明時には全順序を残す。PORで到達性の同値を確認しても全時系列の観測に対する実行証跡を生成しない。

## 6. 重点探索と網羅カタログ
順序は明示義務・reset/error/flush・境界・共有資源・priority・競合・未検証の高次interaction→その他を候補とし、agingで低頻度familyの飢餓を防ぐ。graphから独立と見えるものも優先度調整に限り、依存不明は保守的に残す。t-wise covering array（2/3/4-wise等）、ランダム、境界サンプリング、mutation targeted search、SMT反例からの追加caseは検証漏れ発見と初期パタン生成を速める。各サンプリング法の対象t組の合法集合、自動生成できなかった組・未確定制約を別集計し、t+1以上の全域に外挿しない。t-wise対象100%でも全組合せ・時間順序・観測義務100%ではない。
例: 3つの二値要求 A/B/C の全8行のうち111だけを除いた7行でも、各2変数の4通りは出現する。しかし三つ同時の優先/エラー/副作用は未検証。高次familyの登録と反証探索を別で維持し、陽性指摘が0でも無条件停止しない。AIは未探索familyや危険な候補を提案できるが、solver/台帳の除外を決定しない。

## 7. Symbolic gap search と集合格納
v0.63に従い、義務Oごとに E∧C_O∧¬(H_1∨…∨H_n) を構成し、既存の承認済みcheckpointの意味的充足領域Hのみを使用する。Cの非空性、型・条件・時点、適用性を先に検証。明示caseが大量に存在する場合はordinal区間集合、圧縮bitmap、Trie、BDD等を候補にして差集合を計算。一意key・同scopeの集合表現のみ採用し、可変順序/別partition/別profileでは再正規化。BDDは変数順に敏感、node予算を設定し過大時にsolver/分割へfallback。未知/partial BDD/集合を完全な0集合や全集合に変換しない。区間圧縮は隣接した同義務・同評価の範囲に限定し、端点/重複を検証。
既知のgap witnessを取得したら、型・合法性・未充足checkpointを検証→設計者が読める最小条件候補→原文/既存パタンに関連付け。複数gap探索で既検出assignmentやregionをblocking clauseで除く際、証明済みregionだけは完了分類可、単なる同類判定は候補グループ化に限定し未探索域を残す。反例0はvalidなscope-limited UNSAT又は全探索で裏付ける。到達性、未定義仕様、検証パタン不足、checkerの不適切/未実行を混同しない。checker/observable/time別の不成立をbitset和集合で隠さない。v0.33のpattern削減は別段階、計画充足と実検出能力の承認が必要。

## 8. 永続化・集計・再開
v0.74のlease/fencingとv0.32のFrontierを利用。SegmentLedgerはraw範囲を排他的に管理: pending,expanded_valid,expanded_unknown,pruned_proven,represented_proven,structural_invalid,deferred,out_of_scope等。構造不正は診断対象、prunedの条件UNSATと承認済み適用除外は別軸。対象族内の厳密ordinal範囲がある場合に限り、N=各状態の互いに素な範囲長総和を検査。pending/deferred/unknown/stale/out_of_scope、未展開family、未承認分割を明示。raw N、合法性確認済み数、重複代表化の範囲、証明済み枝刈り数、生成ユニークcase、評価済み義務数、未判定、承認済み、実検証PASSを別集計。分母を推測しない。証明付き代表classのmember数が不明ならnull。
子範囲登録、処理結果、証明参照、cursor、集計、outboxを同一DB transactionでcommit。中断/予算超過/timeoutはpartial。resume時にplan revision/digest/lease/入力版を照合、重複登録なし、子範囲抜けなし。plan変更は新revisionで影響を再評価。引継ぎでは変化前の範囲・承認・証跡を履歴保存。cache key=完全な入力scope/typed partition/model/source/assumption/goal/solver engine/version/bound/reduction policy/monitor digest。条件やgraph変更により候補を再評価（v0.79/80）。古い証明で新しい要求を刈らない。
列挙完了=全scope内frontier処理済みまたは妥当な証明で範囲分類済み。評価完了=対象義務と適用の未判定がない。review完了と計画充足/実検証は既存35に従う。サンプリング完了を列挙完了としない、scope外を分母から黙って取り除かない。

## 9. 具体例・Workbench
同期FIFO depth8のoccupancy 0..8、write/read/reset各二値で72生入力条件。同時fullはwrite拒否/read受理→7、emptyでは逆。v0.32の40区間ケースは候補の分割であり、各区間の表現値を実行すれば全内部状態・dataを検証したことにはならない。pointer wrap/memory非更新/rd_valid/rd_data保持の独立義務を省略しない。FIFOのH=3、初期occ0、入力3bitの512列はprefix共有や完全な観測monitorをもつ状態射影で計算量を減らす候補。未提示データ値や実RTL、X/Zは範囲外/未対応。MSHRは同line merge/refill・waiter空き・一時資源解放、AXIはAW/W/BとID/owner、NoCは同VC send/credit returnとcredit境界、複数Cycle介入を別familyとし、既存fixtureの原文で合法性・期待を確定する。
真理値表/動作Matrixのセル選択→対象条件・資源/transaction・時系列枝を展開。行を仮想化、lazy pagingでCoreから取得（全直積をbrowserへ転送しない）。削減classを開くと元の範囲、代表値、根拠、solver scope、残り、未判定、反例を表示。上部に現在family、maxArity/H、raw N（未知なら不明）、処理済み/未探索/証明付き枝刈り/未判定を分離。選択に応じて既存左右比較に仕様根拠・RTL・検証パタンと最初の不足checkpointを表示。scope拡張/予算設定/再開は明示操作。UI filterは探索義務と分母を変更しない。MVPの33/34を維持し、追加API/DDLは別レビュー。

## 10. 性能/受入
Phase A: lazy ordinal・prefix accounting・安全な前提下のpruning。Phase B: incremental solver、集合差分、依存優先・t-wise sampling。Phase C: 検証済みsymmetry/POR/状態併合を適用可能scopeだけ有効化。各方式を小規模全列挙・独立oracleと比較し、不一致なら無効化する。有限toyでは合法解集合、未探索/枝刈り件数、穴/反例集合、代表化の対象義務、状態/履歴を比較。大規模候補10^6/10^9以上の生直積はBigInt計数・遅延生成のstressであり、全域の検証済みを意味しない。
評価項目: 初回不足witness時間、全scope分類時間、solver呼出/展開prefix/state数、prune/再利用率、raw件数と評価件数、処理throughput、peak RSS/DB容量、timeout/未処理/誤除外、全探索との差分、mutation検出差。cold/warm、96の30回/条件、fixture/model/engine/OS/CPU/RAM/設定固定。未完了の短時間を完了speedupにしない。全量に対する改善率や目標秒数は実機計測後決定。
CFAST-X01〜08: 巨大ordinal計数/順位変換、排他的prefix分割、既知UNSAT/unknown/非法刺激、予算停止/残数、枝刈り後の解集合同値。
CFAST-X09〜16: 代表値の過大主張、資源非対称、順序/履歴保持、t-wiseと高次不足、symbolic gap、同一版invalid cache、状態監視・bound。
CFAST-X17〜24: 増分solver同値、分割refinement、永続cursor/lease、複数worker重複、正式proof/独立gold、実EDA/fixture、性能、GUI。
限定合成試験は有限軸rank/unrank、Boolean CNFの部分割当矛盾によるprefix枝刈り対全列挙、有限interval差集合、t-wise対全組合せ、toy状態＋history monitorのprefix併合対全列挙、事前正規化済み削減gateに限る。固定vectorに加え、決定論的seedのBoolean CNF100件とtoy時系列100件を全列挙と比較する。比較一致は実設計の網羅性・性能証明ではない。実SMT/RTL、一般POR・対称性証明、DB永続/並行worker、実測高速化、GUI/独立gold・正式契約統合は未実施。
