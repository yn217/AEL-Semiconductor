# 決定論的検査エンジン・実行台帳契約 v0.78（EXT-145候補）

## 1. 目的・範囲
19/20/28/89〜92/96、v0.42/43/45/47/63/65/66/76/77を補完。半導体仕様・elaborated RTL・検証パタン・証跡に対し、AI出力を判定器にせず、型付き規則と独立エンジンによる構造・条件・時間・証跡検査を実行する。AIは検査候補の追加、未定義の質問、診断説明のdraftのみ担当。既存MVPのcheck・schema v1・CLI終了コードは維持。M3で本契約の追加検査基盤、M4でAI変更gateに接続。機械可読化されていない自然言語の全意味検査は非対象。機械検査が通っても要求承認・DUT実行PASS・sign-offを意味しない。

## 2. 検査責務・rule registry
| kind | 入力 | 検査 | 主な対象外・未対応 |
|---|---|---|---|
| schema/ref | 正規record・anchor | schema/ID/kind/参照/版/原文span、必須role | 自然言語の意味 |
| typed_structure | IR/elaboration | port方向/幅/符号/配列、端子接続、型変換、階層、driver/load | 未解決blackbox、SV未解析構文 |
| graph_rule | 構造依存 | 指定bit/方向/辺種別/FF境界の禁止経路、依存循環 | 動作到達性・実伝搬速度 |
| condition_rule | 型付き仕様表/義務 | 合法領域の穴、重複、期待競合、包含/同値 | 未定義期待、抽象化未承認 |
| temporal_rule | edge/phase付き式、trace/遷移 | 受付、保持、更新、優先、reset、順序、timeout | 未対応CDC/4-state/非有界条件 |
| semantic_compare | 仕様/RTL意味モデル | 双方向差分・観測対応、許容集合 | 未解決mapping、モデル対応未確認 |
| evidence_check | 実行manifest/結果 | 版/実刺激/Checker/終端/義務対応、証拠欠落 | 生ログだけからの検証合格確定 |
| external_adapter | EDA run契約 | compile/lint/formal/simulation等の結果取り込み | toolの対応外・未実行 |
| human_review | 元資料/指摘 | レビュー要否/状態の機械確認 | 人の判断自体を機械PASSとして生成 |

CheckRuleDefinition {id,revision,kind,ruleDigest,description,sourceAnchorRefs,policyRef,severity,selectorRef,applicabilityRef,inputContractRef,engineRef,engineVersionRange,requiredCapabilities,dependencySpecs,proofRequirement,outputContractRef,resourcePolicyRef,defaultRequired}。規則の必須性と違反によるblocking、検査実行成否を別フィールドにする。プロジェクト独自の規則を追加可能とするが、EXT-109の配布・rule pack詳細は別契約。承認済みrulesetが正本、AI追加規則はdraft、対象実装の修正と同時に期待・規則・runnerを改変して合格を作らない（v0.47）。rule変更は版本・比較対照・reviewを要求。複数同種ruleの競合は診断し、順番で優先を暗黙確定しない。

## 3. 入力・計画・対象ID
CheckPlan {id,revision,snapshotId,profileId,indexDigest,rulesetDigest,policyDigest,engineRegistryDigest,targetInventoryDigest,enumerationState,resourcePolicyDigest,requiredCheckKeys[],optionalCheckKeys[],dependencyGraphRef,authorizationRef,basePlanRef?}。
CheckTarget {key,ruleRef,subjectRefs,instanceRef?,conditionPartitionRef?,observableRefs,domainRef?,phase?,profileId,inputArtifactRefs,dependencyRefs,applicability,expectedProofScope}。keyはruleId/revisionと安定subject ID、profile、partition/observable/phase等の型付きtupleを正規化。順序は明示意味を持つ配列のみ保持し、集合は既存canonical規則でソート。IDを文字列単純連結して衝突させない。生成対象数ではなく一意keyを分母にする。
対象抽出は承認済み仕様/IR/義務の正規索引から決定論的に展開。仕様義務、実装構造、パタン、runの対象集合を独立に列挙。既知対象を評価中に追加・削除しない（新plan revision発行）。対象条件がunknownなら保留targetを保持。空の対象集合が正常となる場合も、完全な列挙・適用根拠・承認済みno_required_checksの判定を必要とし、既定はno_targets/incomplete。lazy列挙はfrontier/cursor、未知分母はnull、予算打切りを未処理として保存。
各targetのinputDigestは全実入力（原文生hash、IR/index、profile、型、scope、mapping、承認済み仮定、rule、エンジン/adapter版、実行引数・制限・必要に応じseed、依存成果物digest）の正規射影から算出。取得した外部artifactは読み取り固定し、入力収集中のファイル差替え・profile混在を検出。時刻によって必要性が変わるwaiver等は評価基準時または有効性状態を明示し、cache再利用時にも期限を再照合。

## 4. 実行の再現性
EngineDescriptor {id,version,implementationDigest,capabilities,supportedRuleKinds,supportedInputVersions,determinismClass,resourceLimits,trustRef}。
determinismClass=pure_deterministic / deterministic_with_pinned_environment / potentially_nondeterministic_external の区別。pure ruleは固定snapshot/profile・typed inputだけを読み、現在時刻、実行順、共有可変状態、乱数、ネットワーク、localeに依存しない。文字順・診断ソート、整数演算（必要な任意精度）、NaN/Infinity排除、Unicode正規化と原文バイトoffsetの分離を定義。浮動小数点が必要な場合は単位・丸め・精度・比較公差を契約し、不明ならunsupported。
エンジン版、build、依存、OS/ライブラリ、ツール設定を記録。外部solver/EDAのseed/threadsを固定可能な範囲で固定するが、resource timeout、witness選択、非決定ジョブまで同一になる保証はしない。結果同値（判定・範囲・診断・意味的に同等なwitness）とartifact完全一致を区別。pure規則の決定論的射影は並列/直列、forward/reverse入力列挙順、cache有無で比較。診断の順序は20のseverity/ruleId/entityId/artifactId/span固定順を優先し、同値時は安定diagnostic key。wall time、attemptId、worker、ログ時刻等は別監査metadata。外部runの実物証跡とそのdigestは保存し、比較正規化で消さない。timeoutの再現性は保証せず、完了判定へ昇格しない。

## 5. DAG・実行状態
CheckDependency {dependentKey,prerequisiteKey,kind,artifactContractRef?,reason}。kind=requires_artifact / requires_pass / ordering_only。
- requires_artifact: 必要な成果物の存在・対応版・完全性・型を要求。上流の違反診断があっても、必要な完全artifactが存在する場合は独立チェック可能。
- requires_pass: 上流scopeの有効な検査成功を要求。unknown、not_run、waived、未承認NAをPASSにしない。
- ordering_only: 上流試行が終端へ到達することのみ要求。ただし同一入力の有効な成果物が必要な場合はrequires_artifactを使用し、旧版結果を混ぜない。
依存DAG循環、存在しないkey、self edgeはplan error（設計のsignal graph循環・階層循環とは別）。Kahn法などで安定ready queueを生成。独立targetは並列実行可能。上流失敗は必要な下流だけblocked、独立検査を継続。unknown/timeout/plan不正、依存blockedを検査対象から削除しない。lease/attempt/cancel/CAS/再開はv0.74を再利用。停止時点のfrontierと結果を永続化・同一transactionで台帳と集計更新。結果採用はscopeDigest/inputDigest/engineDigest/planDigest/lease有効性と権限を照合し、後着旧試行を隔離。
UI/APIは executionState=queued/running/finished/interrupted/blocked/canceled と verdict=pass/fail/not_applicable/unknown/unsupported/error/not_run/timeout/stale を別軸で扱う。ruleが不適用でも型・参照・capability等の必須静的検査を先に実行し、条件falseで静的違反を隠さない。

## 6. 内部評価器・意味境界
### 6.1 構造
89/92のendpoint、slice、型、方向、変換を検査。接続幅が異なる場合、承認済み明示変換と期待の一致を確認し、任意の暗黙切捨て/拡張を成功扱いしない。未知幅・未解決instanceはunknown。親子階層の循環と接続依存graphの循環を混同しない。原文対応・同一instance・profileを検証。
### 6.2 経路禁止
DesignRule forbid_dependency は対象slice、辺種別、方向、直結/推移、sequential boundary、条件/構成scopeを明示。正規化した有向graphで既知確定辺の経路を探索し、検査範囲に合う禁止経路があればfailとwitness。保守的・未解決辺のみの可能経路はunknown。完全な対象graphの必要範囲が探索済みで確定/可能経路なしの場合に限りscoped pass。不完全graphのpath不在はunknown。条件付き経路は構造的存在と実際の制御条件同時成立を分離し、論理到達性の確認を要求するruleでは条件付きSAT/時系列検査を別実行する。
### 6.3 条件表
承認済み有限領域またはsolverで合法D・仮定Aを確認。各対象行に対し適用条件Ci、期待Eiの適用件数・未適用・重複・競合を独立出力する。重複自体は仕様が排他性を要求する場合に違反、同期待の重複を常に競合としない。別期待が同時に必須で同時充足不能な場合はconflict。同じ観測・型・時点・単位で比較。空領域、未知期待、未知適用条件、未探索部分をPASSにしない。既知の穴/反例は部分探索でも独立診断として残し、全域網羅とは区別。許容集合や優先規則は承認済みのものだけ評価。
### 6.4 時間・Checker・証明
v0.43/46のpre/sample/postとtyped bindingを使い、同じedgeのpreとpostを取り違えない。X/Zの値と評価unknownを分離。v0.66の観測、vacuous、checker無効・未完了等を別判定。v0.65の合法状態/到達確認、有限scope/非有界/抽象化を保持。判定要件が非有界のとき有限scope PASSで充足しない。solver witnessを型・制約・目標条件で独立検証、証明artifactがない外部UNSAT報告を独立証明済みとしない。

## 7. 検査結果と証跡
CheckResult {checkKey,planRef,planDigest,scopeDigest,inputDigest,engineRef,engineDigest,attemptRef,executionState,verdict,coverageState,evaluatedTargetRefs,unprocessedRefs,diagnostics,witnessRefs,proofRefs,artifacts,limitations,determinismProjectionDigest}。
Diagnostic {ruleId,checkKey,severity,code,entityRef,artifactRef,span,conditionRef,observableRef,phase,observedValueRef,expectedValueRef,relatedRefs,reason,witnessRef}。原文spanは既存anchorと一致。出力の同一key重複、未知key、版不一致、記録されていない実行、必須witness/証明・範囲欠落、未信頼runnerを拒否。既知反例の存在と探索完了フラグは独立。過去のFAIL/waiver/実runは非破壊履歴。guard/Checker/solverのPASSはそれぞれの範囲に限り、仕様義務充足や製品符合を別判定。
CheckRunSummary: knownTotal（未展開ならnull）、knownProcessed、pass/fail/NA/unknown/unsupported/error/not_run/timeout/stale/blocked、承認済み除外、waived、未展開frontier、必須範囲completeを別集計。keyごとに一意計上。FAILがあればblocking/severity規約に従う。必須結果のPASS以外はレビュー済みNAの正当化を除き完全成功を妨げる。waiverはwaivedとして別表示し合格数へ加えない。必要結果が全て揃い、適用された検査が存在し、未解決の必須項がない場合のみscoped_pass候補。正当に全対象NAの場合はnot_applicableとし、空集合でscoped_passにしない。gate規則はv0.47に従い人レビューが別途必要。任意検査失敗は必須状態とは区別し、診断を隠さない。

## 8. Cache・増分・性能
入力digest及び全依存artifactの適合、engine implementation/version、ruleset/policy、proofScope、capability、認可を比較し、完全一致の検査済み成果物のみcache候補。timeout/partial/unknownの後続再試行を恒久PASSにしない。古い診断やwaiverの有効性をcache値で代用しない。依存閉包の不明や負の検索結果への影響も無効化（v0.76）。増分結果を全再検査の決定論的射影と比較し、一致が確認できる範囲で早期再利用。増分RTL詳細はEXT-146、graph探索最適化はEXT-147、条件探索最適化はEXT-148。
優先度は静的schema/型→局所rule→関連意味rule→高コストsolver/EDAの候補順、ただしDAGと承認済み義務が優先。1万要求/5万リンク/100万RTL行は評価候補、各カテゴリtarget数・時間・p50/p95・CPU/メモリ、cache hit、増分/全量同値、timeout率、未探索・エラーの割合を計測する。予算超過はpartial、性能目標達成を検査省略で作らない。外部toolのライセンス並列数をrespectし、無断外部実行や課金をしない。

## 9. CLI/API/Workbench
既存sael check --strict --rule RULE --baseline FILE、20のexit codeとJSON基本契約を維持。追加候補としてcheck plan/run/status/report（コマンド体系と互換要否は正式レビュー）、snapshot/profile固定の診断一覧、rule/target/証跡詳細、再実行・取消操作を提案。CLI exit 0は処理成功でありDUT PASSではない。blocking違反・strict未完了は既存規約の非0、設定/内部/解析エラー2、ユーザー中断130。未実行を成功の空配列にしない。baselineは比較であって違反を自動waiveしない。書込は別権限、原文/RTL非破壊。
Workbenchは左に仕様原文、右にRTL又は検証パタン、診断選択から原文span・対応条件・instance/profile・反例waveformへジャンプ。rule一覧に適用判定、エンジン/capability、入力版、検査結果、検査範囲、未実行理由を表示。正当化済みNA、timeout、未対応、staleを色だけでなく文字でも区別。UIのフィルタは集計分母と検査義務を変更しない。AI説明は根拠への案内であり判定更新権限を持たない。

## 10. 半導体IPの具体例
同期FIFO: examples/sync_fifo/specs/fifo.mdのREQ-FIFO-003/004/007の受付条件をempty/middle/full×wr_en×rd_enの12領域として登録。Full同時要求はwrite拒否/read受理、DEPTH8のpre=8からpost=7。Full同時要求行を削除した変異はgap、bypassでwriteも受理する別規則を同時必須として追加した変異は期待競合。受付の表を通してもpointer/メモリ保持・read応答・resetは独立rule/checkpointの検査が必要。構造ルールとしてread要求→write許可への組合せ依存を禁止するには別の承認済み設計判断が必要で、機能仕様から自動導出しない。
AXI Write Arbiter: WLAST提示と受理の区別、WVALID∧WREADY∧WLASTが成立するedgeでのowner処理、B受付前の新規AWの制約は型/時点付き別rule。AW/W間の構造依存の検査と実際のhandshake/owner保持の検査は別種類。これらは既存fixture仕様に基づく説明例であり実RTL検査結果ではない。

## 11. 受入・段階
DET-X01〜08: rule/target識別、DAG循環・欠落、入力順序の変化、並列/直列同値、旧版/重複/未信頼結果、必須未実行・NA・空集合を検査。
DET-X09〜16: FF境界を越えない禁止経路、確定パス、保守的パス、部分graph、条件穴・重複・競合・空領域・未知期待を検査。
DET-X17〜24: 依存結果failとartifact依存の区別、timeout/blocked/partial、cache失効、全量/増分一致、独立runnerとscope、実EDAの証跡連携、実GUI。
合成参照試験は正規化済み小規模graph、有限Bool適用表（単一observableの単一値期待、優先なし）、計画済みkey・事前検証済み結果フラグに限定。真のRTL elaboration、AST型検査、SMT/EDA、DB並列実行/復旧、cacheの実測、独立gold/GUI・製品実装は未実施。正式schema/OpenAPI/DDL、エンジン・ライセンス選定、規則pack・CIは別レビュー。
