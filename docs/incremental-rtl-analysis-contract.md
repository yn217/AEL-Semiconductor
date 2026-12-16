# 増分RTL解析・段階別キャッシュ契約 v0.79（EXT-146候補）

## 1. 目的・範囲
13/20/28/89/92/96、v0.45/47/76/78を補完。大規模SoCのSystemVerilog、SVA、UVMの編集時に、影響する解析単位と下流結果だけを再計算し、影響しない計算結果を安全に再利用する。最優先は全量解析との意味・原文位置・診断の同等性であり、速度を優先した解析省略は禁止。MVPのL1構文解析、既存snapshot ID/schema v1/APIを維持。増分解析はM3の最適化候補。特定frontendや実測性能を確定しない。暗号化IP、vendor拡張、動的UVM構成など、未対応領域は明示する。

## 2. 解析段階と再利用境界
| stage | 主入力 | 成果物・再利用単位 | 無効化例 |
|---|---|---|---|
| L0 source | 正規相対path・生バイト | immutable source blob/line map | 編集、rename、encoding |
| PP（L1前処理） | ordered compilation unit、macro状態、include解決、frontend option | unitまたはfrontendが安全と証明したsegment、展開span | include順、macro定義、条件コンパイル |
| L1 syntax | PP出力・文法 | AST/原文mapping | syntax、macro展開、source map |
| L2 resolve | AST、名前解決、package/import/type/function | compilation unit・namespace/definition、symbol/type | typedef、wildcard import、implicit net、shadowing |
| L3 elaborate | 解決済み定義、profile、階層、parameter/generate/bind | elaboration instance・接続・完全性診断 | override、parameter依存、top、generate、bind |
| graph/index | L2/L3、対応snapshot/profile | driver/load、bit mapping、逆引き、span/search index | 接続・幅・scope・原文位置 |
| checks/trace | IR/graph、仕様・rule・対応・証跡 | v0.78検査target・候補mapping、影響台帳 | 要求・Checker・変化した依存 |

L0/L1が現行であることとL3が現行であることを別管理。解析frontendがcompilation unit単位の増分解析しか保証しない場合に、AEL側でmoduleだけを差替えて混合ASTを作らない。キャッシュ再利用候補の粒度はadapter capabilityと試験で決める。semantic digest一致を理由に旧snapshotの原文spanや旧index結果を現行扱いしない。

## 3. 型・版固定
AnalysisPlan {id,revision,projectId,baseSnapshotId,targetSnapshotId,profileId,compileManifestDigest,adapterRef,adapterVersion,implementationDigest,capabilityDigest,normalizerDigest,requestedStages,resourcePolicyRef,dependencyIndexRef,authorizationRef}。
CompileManifest {snapshotId,profileId,orderedCompilationUnits,orderedSources,orderedIncludeDirs,defines,topModules,parameterOverrides,libraryMappings,languageMode,toolMode,allowedEnvironment,externalLibraryDigests,sourceInventoryDigest}。orderedSourcesとincludeDirsの順序、compilation unit境界、define/undefの順序、-f/-F解釈、ファイルパス表記の意味を維持。実際に解決された依存も保存し、未解決環境変数や未追跡ライブラリは診断。Git commit/mtime/sizeだけで同一性を決めない。
AnalysisUnit {key,stage,scopeKey,ownedEntityRefs,dependencyRefs,semanticInputDigest,rawInputDigest,sourceMapDigest,analysisQuality,artifactRefs,diagnosticRefs,coverageRef}。scopeKey=(projectId,profileId,compilationUnitId,definitionId?,canonicalInstancePathSegments?,parameterBindingDigest?,elaborationContextDigest?)。同じ定義の別instance、別profile、別parameterを統合しない。pathSegmentsは92の型付きパス。lookup名や表示path文字列だけでは同一性を認めない。
DepEdge {consumerKey,providerKey,kind,scopeDigest,conditionRef?,resolutionState,impactKind,provenanceRef}。kind=file/include/macro/compilation_order/definition/package/type/constant/function/lookup/query_scope/parameter_binding/generate/parent/child_port/bind/hierarchical_ref/interface/modport/driver_load/trace/check/evidence。impactKind=preprocess/syntax/semantic/source_map/derived_index/assessment。確定した辺と保守的辺・未解決辺を別管理。解析単位は成果物生成依存と論理信号接続循環を混同しない。
LookupAudit {queryKey,namespaceRef,lookupKind,searchedScopes,orderedCandidates,selectedRef?,missingCandidates,inventoryDigest,complete}。成功時も、先順位候補、未解決候補、探索済みnamespaceを保持し、0件だけでなく「以前はAを選択、追加されたBが優先」を無効化できるようにする。
InvalidationPlan {id,baseRef,targetRef,changedRoots,addedRoots,deletedRoots,changedLookupKeys,changedProfileFields,affectedUnits,affectedStages,frontier,reasonPaths,unknownRefs,fallbackScope,closureStatus}。根拠と再計算理由を逆引き。ReusedArtifact {unitRef,artifactDigest,oldSnapshot,targetSnapshot,semanticKey,sourceMappingRef,dependencyValidationRefs,quality,limitations}。

## 4. 変更確定・影響伝播
1. 編集通知を最適化の入口とするだけでなく、旧新manifestの正規pathと生バイトhashを比較しadd/delete/modify/rename候補/設定変更を確定。読み込み中変更は再読込又は中断。renameを内容一致だけで同一参照とせず、include、filelist、`__FILE__`、探索順、anchorへの影響を確認。保存途中の一時ファイルを正本化しない。
2. 旧依存graphと新入力インベントリを使用し、既知の変更root・削除root・新規追加root・namespace/lookupの変化・adapter設定変更からreverse closureを展開。旧辺だけでは新たな依存や未解決参照の解消を取りこぼす。再解析で新辺/削除辺が見つかったら先のplanを追補し、旧新辺の双方の影響を保守的に評価する。
3. 新しい辺の相手や名前候補の依存は閉包のfrontierに追加。影響単位毎にstage reasonを保持。複数変更の和集合・重複除去は型付きkey。相互依存unit/SCCはadapterが安全に再計算できるまとまりで扱い、解決不能・循環で勝手に古い計算値を混ぜない。階層包含循環は92/89のエラー。
4. 依存変更の波及が尽き、必要なartifact/mapping/診断が確定した場合のみclosure_complete。影響域・解決順不明、未知依存、依存索引破損、計算打切り時は適切な上位単位へ拡大（unit→関連top→profile全量、必要なら影響profile全部）。不明scopeを無関係とみなさない。全量でも解析不能ならpartial/error。全量結果との同値を検証していないadapter/構文種別は初期状態で安全側の全量実行とする。

## 5. SystemVerilog固有の無効化
| 変更 | 最低限再解析する範囲 |
|---|---|
| macro/include | include利用unit、定義を共有する後続compilation segment、条件展開の増減、macro定義/呼出のspan。guardやdefine/undef/再定義を含む |
| orderedSources/includeDirs/library追加・削除 | 順序変更の影響unit、名前/ファイルの成功・失敗lookup。追加された同名header/moduleが既存解決先をshadowする場合を含む |
| module内部の式/always/assignment | 該当定義と展開instanceの構造・ドライバ/ロード・関連規則。外部意味影響は別検査 |
| port/parameter/type署名 | 利用instance、親接続、slice/幅変換、下流参照・依存、verification bind |
| package typedef/localparam/function/import | 直接/推移consumer、parameter評価、enum、型構築、wildcard lookup。名前の追加/削除だけでも再解決 |
| parameter override/hierarchical ref/defparam相当 | 対象instanceと依存する子・親・cross hierarchy。override優先規則はfrontend。追跡不能はprofile全量 |
| generate if/for/array | active instance集合の追加・削除、named block/implicit genblk番号などのパス変化、SVA/UVM/traceの参照再解決 |
| interface/modport/bind | 使用instanceと接続方向・clock・bind対象集合。型/階層による広域bindやwildcard対象は新規instanceにも再評価 |
| SVA property/clock/disable | checker正当性・観測条件・証跡対応をstale化。RTL動作の変更と別軸 |
| UVM class/override/config | 静的継承/参照/TLM、run manifest対応。実factory解決・実test・sequenceは実行証跡を要求 |
| source-only change | raw snapshot・line/byte/UTF-16 mapping・検索・アンカーを更新。意味再利用は前処理/型付き意味射影と依存閉包が一致したと独立確認できる場合のみ |

コメントや空白編集でも、macroの改行継続、directive、`__LINE__`、source map、token境界の意味変化を確認する。拡張子・diff行種別だけでsemantic unchangedと認定しない。port署名が不変でもモジュール内部の動作/データ依存/時間変化は検証へ伝播する。L3 cacheは同じparameter値のみで共有しない。親context、macro、package/typedef、interface actual、bind、階層参照、clock/reset domain、scope固有の診断/名前生成等を必要な限り含め、文脈非依存と検証済みの計算だけ共有する。

## 6. 再利用・新snapshot構築
StageCacheKeyは既存canonical digest契約に従い、stage、正規unit key、ordered dependency artifact digest、rawまたは承認済みsemantic射影、compile context、adapter/normalizer/schema/tool実装版、capability、parameter/override、索引policyを含む。semantic cacheとsource map cacheを分ける。snapshot全体のdigestを常にstage keyへ入れると増分効果を失うため、一致が検証された完全なstage入力集合をkey化するが、新snapshotへの参照・所有権・権限を別途検査。入力集合の完全性が未知なら全体scope keyへ格下げ又は再計算。失敗・unknown/partialのartifactを完全成功へキャッシュ昇格しない。
同一意味の再利用時も現行source blobとmapからspanを再解決し、rawDigest/byte offset/Unicode/UTF-16/非連続spanを検証。generated elementの原文を架空生成しない。artifact内部の旧snapshot内nodeIdを、そのまま新snapshotの公開IDとしない。current scopeのentity/mappingを再生成、永続anchorは10/19の再対応候補・承認規則に従う。旧版reviewやwaiverは根拠・意味・期限の一致を検証しない限り現行承認しない。
cacheはローカル既定、プロジェクト・権限境界外の再利用は明示policyと機密分類が必要。immutable artifact、hash検証、サイズ上限、原子write、参照count/pinを保持。生成cacheはGit正本に登録しない。cache破損/版違い/未知依存では削除・再構築または安全側停止。原文とユーザー注釈をcache evictionで消さない。

## 7. 原子的公開・中断
v0.74/28に従い、ReadManifest→Plan→PP/parse→resolve→elaborate→graph/index→check stale propagation→validate→publishをstaging DB/immutable artifactで実行。並列unitは同一凍結scopeで独立計算、依存DAGの成果物digestを要求し、後着の旧worker/lease/plan結果を隔離。生成中は旧snapshotの参照を維持し、その版を明示。対象がさらに変更された場合、進行中jobを歴史snapshotとして完了させるかcancel/requeueし、現行版へ混ぜない。
publish直前に入力manifest、targetSnapshotId、profile、lease/epoch、期待current generation、依存閉包/参照整合をCAS/Durable transactionで照合。完了した全stage又は明示partial（正常/未解析範囲を区分）を世代として原子的に公開。必須検査が不完了なものにready/complete表示をしない。取消/失敗で無効な中間DBをcurrentにせず、原本・旧結果を保護。現行＋直前、pin中の旧版、保存要否は28/98に従う。復旧時はstaging artifact検証、旧lease無効化、現行manifest再取得。復元前の未確定結果を無条件採用しない。

## 8. 変更影響と検証結果
再解析対象、意味差分、原文移動だけ、未解決、実行証跡staleの5つを独立表示。TraceLinkの人工的な付替え、旧行番号の適用を禁止。承認済み要求とRTL対応が不変でも、checker/stimulus/compile profile/run artifactの変更でv0.78の検査結果を再評価する。過去の実runは当時のtree/compile/seed/tool/証拠の事実であり、新RTLへ転記しない。検証義務の再利用・証跡の有効性は別の承認手続きを経る。負のlookupやno_spec_foundの根拠も新規対象で再評価（v0.76）。変更されたnodeからspec/verification obligationへの逆引きで必要な再確認キューを生成し、AIは質問や修正案のみ提案できる。

## 9. 全量比較・性能評価
### 9.1 同等性
同じtarget snapshot/profile/adapter/設定の全量解析をoracle候補とし、次のcanonical projectionを比較: active definition/instance集合、parameter binding、型/幅/符号、port/connection/bit mapping、参照解決とunresolved、process/driver/load/control依存、SVA bind/phase、静的UVM参照、原文span/検索逆引き、quality/診断、v0.78の対象・結果・未処理。snapshot内一時IDは意味キーで対応付け、source spanやprofileを削除して一致に見せない。診断時刻・artifactの内部allocation順のみ別比較。全量と増分の両方が同じバグを持つ可能性があるため、小規模fixtureでは独立正解/故障対照も併用。増分試験が不一致なら該当粒度をdisable、全量へfallbackし原因と再現入力を保存。
### 9.2 評価シナリオ
- FIFOのコメントのみ/Full受入条件変更、WIDTH/DEPTH override違いの2instance、generate枝増減。
- 共通packageの型・localparam変更、別containerへのrename、shadowingする同名include追加、未解決module追加解消。
- bind対象増加、SVA clock/disable変更、UVM factory候補、include循環・構文エラー・削除。
- 複数profile、順序変更、取消、同時保存、adapter version変更、cache破損、旧結果遅延。
小/中/100万RTL行の候補fixture、ローカルSSD、Windows10/11/Linux、96の測定規則（原則30回/条件、cold/warm分離）で計測。全量T_fullと同一変更後増分T_inc、speedup=T_full/T_inc（0/未完了ならN/A）、解析時間・index公開まで・old version保持時間・CPU/RSS・disk・cache hit、再解析unit比・影響profile数・fallback率・差分不一致件数を別記。全量比較に要した時間は検証modeのコストと分けて表示。初期研究目標は局所編集に対して全量より短縮し、全量比較の不一致を許容しないこと。具体的な秒数/倍率は実機測定で決定し、基準未達なら省略で達成しない。
全量比較はCI/検査モードで全編集系列、運用は承認済みcapabilityと定期全量監査、手動full切替を提供。adapter/normalizerを変更した場合は試験やり直し。

## 10. Workbench・CLI
左の仕様と右のRTLのsnapshot/profileを固定し、現行版生成中は旧版参照と「更新中」を分ける。変更影響タブは変更file/definition/instance、理由経路、再解析・再利用・未解析・fallback、変更前後の幅/parameter/port/依存、再確認すべき要求・検証パタンへジャンプ。raw source mapと意味変更を独立表示。index進捗は既知分母と未展開件数を区別し、未処理を隠さない。
既存sael index --full/--dry-runを維持。追加候補: inspect analysis-plan/status、影響理由のJSON export、full比較mode。APIは20のsnapshot/profile/cursor・旧応答拒否を維持。正式API/DDL/schemaはレビュー後。

## 11. 受入・限界
INC-X01〜08: 生hash/rename、include/define/順序、成功/失敗lookup、package追加、profile分離、instance parameter、旧新辺、依存不明fallback。
INC-X09〜16: active generate追加/削除、bind候補、SVA stale、source map/原文span、cache key、旧結果拒否、索引不完全、全量比較。
INC-X17〜24: 同時編集、cancel/crash、macro環境、cross hierarchy、動的UVMの限界、実frontendと全量比較・独立gold、性能測定、実GUI。
限定合成参照試験は事前正規化した依存キー・lookup key・旧新graphによる無効化、stage cache/publishゲート、小規模DAGの増分計算と全量計算比較に限る。実SV frontend、macro preprocessing、elaboration、OS watcher、DB transaction、source-map実装、実RTL/EDA、性能計測、独立レビュー・GUIは未実施。既存MVPを変更しない。
