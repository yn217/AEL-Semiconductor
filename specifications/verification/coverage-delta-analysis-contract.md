# Coverage差分解析・検証網羅性退行契約 v0.71（EXT-134候補）
## 1. 目的・範囲
24/57/58/59/63/65/66/72、v0.32/55/61/63/65/66/67/70を補完。仕様・RTL・検証・計測設定変更に伴う分母/意味/実測/義務の差を独立評価する。高いCoverage%で条件消失・検証退行を隠さない。M2計画台帳比較、M3外部計測導入と意味比較、M4 AI差分説明候補。既存MVP/schema v1不変。
## 2. 比較入力
CoverageDeltaTask {id,baselineScopeRef,candidateScopeRef,metricKind,baselineManifestDigest,candidateManifestDigest,definitionInventoryRefs,obligationInventoryRefs,measurementRefs,instanceMappingRefs,comparisonPolicyRef,approvalRefs,engineVersion}。各scopeにproject/snapshot/release/profile/instance、RTL/spec/TB/compile、instrumentation、tool版、seed/run集合、sample policy、waiver、集約規則を固定。baselineは比較用の旧時点として有効な証跡、candidateは対象版の証跡。旧runを新scopeのPASSへ移さない。比較とmergeは別機能。異版の比較自体は許すが、意味同値が認められない対象について実測差を計算しない。
## 3. 指標の独立性
計画義務(P)、実装(I)、実行評価(E)、合格(S)の24の集合、Functional bin、Code Coverage（line/statement/branch/condition/toggle/FSM）、Assertion attempt/cover、formal、刺激成立、Checker検出能力を別比較。各指標の計数単位と意味を固定。複数metric間の%平均禁止。外部toolのgoal/weight/atLeast/merge等は元データを保持。単純bin率はtool報告率と区別。run集合は同等な実行計画で比較し、試行数や時間が違う場合は測定差の解釈制限を表示。計測0と未計測を区別。
## 4. 定義インベントリ
CoverageMember {id,semanticKey,kind,scopeRef,definitionDigest,predicateRef,sampleEventRef,phase,iffRef,thresholdRef,observableRefs,resourceRelationRefs,obligationRefs,sourceAnchors,exclusionRef}。semanticKeyは安定IDだけでなく意味・時点・対象を照合する候補。ID一致でも範囲/条件/期待/観測/phase/atLeast/instance/除外が変われば差分。Functionalのrange/wildcard/transition/crossを正規化する際は型・X/Z・時間・サンプル回数を保持。CodeはAST/source region、branch outcome、toggle方向、FSM状態/遷移、hierarchy mappingを使用し行番号だけで同一視しない。取込が部分的ならinventoryComplete=false、未取得memberを削除済みとみなさない。分母0/nullは率なし。
## 5. 対応と意味差分
MemberMapping {oldRefs,newRefs,classification,scopeDigest,semanticProofRefs,reviewRef,limitations}。classification=unchanged/renamed_equivalent/modified/added/removed/split/merged/overlap/ambiguous/unknown。候補は安定ID/hash→承認済みrename/instance mapping→型付き意味比較の順。条件差集合はv0.63と同様に合法領域・仮定非矛盾を先に検査し、旧∧¬新、新∧¬旧、交差をsolver評価。刺激集合の同値だけでは観測/期待/phase/量化/thresholdの同値を証明しない。1対多のsplit、多対1のmergeはunion等価・排他/重複・義務対応を審査。旧の広いbin hitは分割後の全bin hitを証明しない。mergeは重複hitの二重計数禁止、tool semantics未確認なら合計を捏造しない。曖昧対応はunknownとして元memberを保持。非承認mappingから測定値移行禁止。分割・統合後の再測定や完全な原eventの再分類を要求し、後者も元runに限定。
## 6. 差分結果
MemberDelta {mappingRef,definitionChange,oldEligibility,newEligibility,oldMeasured,newMeasured,hitTransition,obligationTransition,reasonRefs,comparisonQuality}。definitionChangeは存在/述語/観測/時点/threshold/exclusion等を別列、hitTransition=retained_hit/lost_hit/gained_hit/retained_zero_or_below_threshold/unknown/not_comparable/not_applicable。同一metric、承認済み等価mapping、比較可能な計測条件、両実測既知でのみhitTransitionを確定。atLeast超過を単純hit>0と誤認しない。lost_hitは観測退行であって仕様違反またはRTL regressionの確証ではない。新旧実測の同値は期待の正しさを保証しない。測定互換なしは別列のみ。waiverは期限・scopeを確認し既知FAILをPASSに変えない。新ignore/illegal/未承認除外を分母縮小として独立診断。
## 7. 義務差分・回帰
旧新の要求leaf×acceptance×profile×観点×partitionを24/v0.31に従って棚卸し、適用性/承認/期待/観測/checkpoint変化を評価。旧義務が現行仕様でも必要ならaliasやbin削除で消滅させない。追加義務、条件拡大、観測追加、既存義務への対応喪失、未決→除外、旧PASS→現行未実行、現行FAIL/不完全を別分類。期待値の変更は新旧の合格判定を独立実行。新規binなしの仕様拡大も検出する。明示承認済み要求廃止は履歴保持して適用集合から除外。到達不能候補はv0.65で証明と承認を要求。v0.66/67のChecker/実刺激確認を要求し、bin hitだけで義務充足としない。退行候補から再実行・パタン修正・仕様確認・除外レビュー・計測修復のWorkItemを生成、v0.61/69の回帰と紐付ける。
## 8. 集計と比較可能性
各scopeの通常対象数・既知covered・below threshold・未計測・承認除外・未決・不適用を表示。完全inventory、確定eligibility、全対象計測済み、正の分母の場合のみ単純covered/denominator率を表示。分母が異なる総率は各版の参考値として併記し同一条件の差と主張しない。同一意味・計測条件を認めた1対1のeligible共通集合Cで別の比較表を作り、両実測既知のK、旧covered/new covered/lost/gainedを集計。KがC未満なら共通集合の確定率差なし、既知部分の件数のみ。共通集合の外に追加/削除/意味変更/除外/未対応の件数と根拠を表示。C空/未知なら差分率null。分母と対象inventoryが不完全であれば削除候補と未取得を明示。総率上昇による退行相殺禁止。新旧hit数の差は同等な試行条件でのみ参考計算、機能安全性の証明にしない。
## 9. Gate・保存・性能
必須義務の喪失・未承認除外・現行FAIL・未実行・判定不能を未解決のままsignoffしない。許容閾値や比較不可項目は範囲・承認・期限明示、通常PASSと区別。CoverageDeltaReport {taskRef,scopeDigest,mappingRefs,memberDeltas,obligationDeltas,aggregate,blockedReasons,workItemRefs,status}。status=partial/needs_review/eligible_scoped/blocked/stale/error。旧新正本はimmutable、mapping承認と計測の再利用承認を分離。両version/定義/実測/waiver/mapper digestで結果鮮度管理。安定ID索引、hash group、疎cross、chunk cursorを使用し全Cartesian積の即時実体化を避ける。入力完備時の完全一致候補探索はO(n+m)期待時間、意味比較・split/mergeは別予算。部分停止はunknown/partialと未処理cursor保存、再開は同一scope/lease。
## 10. GUI
Coverage Dashboardに基準版/比較版選択、義務差分・Functional・Code・Assertionの別tab。分母差分と共通比較対象を上部に並べ、中央に追加/削除/変更/失われたhit/未知の行。旧新bin/条件/時点・count・threshold・exclusionの対応を左右表示。義務/checkpoint/仕様原文・RTL/SVA・波形へjump、固定階層図から対象instanceを選択。rateだけの緑表示禁止、同一総率でもlost/gainedを示す。未計測、0、非適用、staleを文字で明示。承認前の差分と回帰実行を分離。正式API/DDL未確定。
## 11. FIFO合成例
examples/sync_fifo/specs/fifo.md REQ-FIFO-007の12代表条件（empty/middle/full×wr_en×rd_en）を対象とする。旧11/12 covered、未達がFull同時要求。新でそのbinを削除して11/11=100%でも、仕様義務は残るため分母縮小と義務対応喪失を診断。Full同時要求binをhitしてもwrite拒否/read受理/occupancy/pointer/memory/read応答の個別checkpointを確認（003/004/006/008等）。middle binを細分化する場合、旧hitを全子binへコピーしない。data/全occupancy/複数cycleを含む完全網羅ではない。値・実測は合成で実RTL計測ではない。
## 12. 受入
固定IDの1対1比較、計測未知、意味変更/threshold/除外、分母変化と義務対応喪失を合成参照試験で確認。実UCIS/EDA adapter、AST/solver、split/mergeの意味証明、実測/GUI/DB、独立goldは未実施。
