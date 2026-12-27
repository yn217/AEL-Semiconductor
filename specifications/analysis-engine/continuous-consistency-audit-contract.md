# EXT-155 自動整合監査契約 v0.91
状態: 候補仕様・未実装。EXT-145決定論的検査、EXT-126反証探索、54章SoC整合、EXT-146〜148増分探索、EXT-152 EDA、EXT-153出力、EXT-154履歴を統合する上位オーケストレーション契約。既存MVP/schema v1/承認権限を変更しない。

## 1. 目的と非目的
仕様・RTL・検証計画・実行証跡の矛盾、未定義、未探索、未検証を継続的に検出する。個別検査を再実装せず既存エンジンを呼ぶ。AIの回答件数や自己申告で完了判定しない。未知の自然言語仕様漏れの不存在、製品signoff、非有界安全性を無条件に保証しない。

## 2. 監査対象の独立列挙
|ID|監査軸|分母・確認内容|
|---|---|---|
|AU01|原文取得|対象ファイル/章/表/図、未解析範囲|
|AU02|要求分解|規範文、条件、例外、受入義務|
|AU03|仕様内部|条件穴、矛盾、優先順位、未定義|
|AU04|仕様→RTL|要求ごとの実装role、anchor|
|AU05|RTL→仕様|状態更新、受付、出力、副作用の根拠|
|AU06|構造|階層、接続、幅、符号、parameter|
|AU07|真理値表|合法条件、期待、観測点、phase|
|AU08|動作系列|状態、順序、並行、競合、到達性|
|AU09|検証義務→パタン|刺激、期待、checker、観測|
|AU10|パタン→義務|根拠なし期待、重複、孤立項目|
|AU11|SVA/Formal|assumption、vacuity、bound、反例|
|AU12|実行証跡|実刺激、checker有効性、終端、版|
|AU13|Coverage|metric別分母、bin、除外、未取得|
|AU14|CDC/RDC|domain、同期方式、reset、waiver|
|AU15|Clock/Power/Physical|SDC/UPF、STA、CTS、条件、予算|
|AU16|SoC/IP統合|接続、address、IRQ、共有資源、性能|
|AU17|構成差|profile、feature、parameter、依存IP版|
|AU18|変更影響|stale証跡、再レビュー、再実行|
|AU19|監査自体|rule/target/結果/証跡の欠落・改変|
各軸は独立したinventoryを持つ。既存リンクからだけ分母を作らない。未取得原文・blackbox・未対応構文はunknown範囲として保持。適用性不明を除外しない。

## 3. 計画と型
AuditPolicy {id,revision,requiredAxes,rulePackRefs,scopeSelectors,triggerPolicy,resourcePolicy,approvalPolicy,waiverPolicy,digest}。
AuditPlan {id,revision,snapshotId,profileIds,inventoryDigests,policyDigest,checkPlanRefs,probePlanRefs,dependencyGraphRef,baselineRef?,enumerationState,frontierRef}。
AuditItem {key,axis,subjectRefs,profileId,conditionRef?,phase?,observableRef?,ruleRef,dependencyRefs,inputDigest,required,applicability}。
AuditFinding {id,itemKey,classification,severity,sourceRefs,witnessRefs,proofRefs,limitations,rootCauseRef?,relatedFindingRefs,reviewState,freshness}。
AuditRun {id,planDigest,attemptRefs,watermark,executionState,axisSummaries,unprocessedRefs,artifactRefs,completionState}。
keyは型付きtupleのcanonical hash。snapshotを固定し、対象追加はplan revisionを発行。既存CheckResult/GapWitness/EvidenceRun/Reviewを参照し判定正本を複製しない。

## 4. トリガー
手動全量、保存後debounce、Git checkout/merge観測、仕様/RTL/パタン/承認変更、profile変更、EDA取込、rule更新、waiver期限、CI/リリース前。ファイル通知はヒントでありmanifest差分で確定。
初期版は手動・CI優先。保存後は軽量検査を候補とし高コストsolver/EDA/AIは明示許可・予算に従う。連続変更はcoalesceし旧runをstaleにする。旧runの既知FAILは履歴保持。

## 5. 実行DAG
inventory固定→schema/ref→構造・elaboration→要求/義務/条件分割→双方向対応→条件/時系列反証→証跡/EDA→統合→独立レビュー→集計/出力。
EXT-145のrequires_artifact/requires_pass/ordering_onlyを再利用。上流失敗は必要下流だけblocked、独立軸を継続。各itemを永続queueで管理しlease/attempt/CASで採用。AI応答に欠落keyがあれば再queue。50件等の件数上限はbatchサイズであり終了条件ではない。予算超過はpartial、未処理frontierを保存。

## 6. 検査と反証
条件穴: 合法環境E、適用条件C、承認済み期待定義D_iについて E∧C∧¬union(D_i) を探索。検証穴はEXT-126のH_i（刺激だけでなく観測・期待・phase・checker一致）を使用。先にE∧Cの充足可能性を確認。SATは反例候補、到達性とmappingを独立確認。UNSATは定義scope限定。timeout/unsupportedはunknown。
時系列はpre/sample/post、clock domain、reset、boundを保持。状態/資源/構成の高次組合せをpairwiseで完了扱いしない。RTLから抽出した期待を未承認仕様として採用しない。
mutationは隔離環境で条件反転、境界ずれ、優先交換、保持削除、誤更新を評価。baseline失敗・compile失敗・等価不明を検出成功に数えない。

## 7. AI独立レビュー
A: 原文から要求・義務・不足候補を抽出。B: RTL/検証側から逆向きに根拠不足を探索。C: 原文と反例を用いて反証・重複・誤検出をレビュー。初回は相互候補を見せず、同一固定scopeと担当keyを明示。AIの一致は証明ではない。
Coreが全keyの応答、引用anchor、型、版、証拠を検査。AIは候補追加、説明、質問のみ。規則・期待・checker・判定を無断変更しない。候補承認後に新planを発行して再探索。モデル/設定/入力digest/attemptを履歴へ保存し機密policyを適用。

## 8. 分類と根本原因
spec_gap/spec_conflict/rtl_mismatch/untraced_behavior/verification_gap/checker_gap/evidence_gap/config_mismatch/structural_violation/stale/unsupported/unknown。
同じ根本原因から派生した診断をgroup化するが元itemと件数を保持。根本原因は根拠付き候補、類似文だけで統合しない。severityとblocking、確信度、判定を別軸。既知反例はpartial runでも表示。

## 9. 完了ゲート
軸別にknownTotal（不明ならnull）、enumerated、processed、pass、fail、unknown、unsupported、not_run、timeout、blocked、stale、waived、承認済みNA、frontierを表示。重複key排除。分母0は根拠付きNA以外no_targets。waivedをPASSに含めない。
scoped_audit_complete: 必須inventory列挙完了、必須item終端、未判定なし、必要証跡有効、適用除外承認済み。完了と適合は別。FAILが確定した全件監査はcompleteだがnonconforming。waiver付きはqualified、無条件PASSではない。scoped_conformantは完了かつ必須違反なし・waiverなし・必要な人レビュー済み。未知仕様の不存在や製品signoffとは別。
既知FAILあり＋未探索ありはnonconformingかつpartial。未探索をFAIL件数に混ぜない。CI gateは既存strict規約を優先。

## 10. 具体例
同期FIFO: empty/middle/full×wr_en×rd_enの12条件でfull同時要求が欠落した場合、AU07/AU09で不足を検出。既存fixtureの期待はDEPTH8でwrite拒否/read受理/post occupancy7。pointer保持、memory非更新、read応答は別義務。12条件だけでFIFO全体完了としない。
AXI: WLAST提示のみでowner解放する実装候補をWVALID∧WREADY∧WLASTの受理条件と比較。backpressure中の保持、B応答、複数outstandingを別義務化。
NoC: credit=0で送信禁止、返却と送信の同時更新、reset時初期credit、共有資源競合を別検査。仕様未定義なら質問候補。以上は仮例であり実検査結果ではない。

## 11. GUI
Audit Workbench: 上部snapshot/profileと軸別進捗、左に階層・監査軸、中央に仮想化finding表、下部drawerに原文/RTL/検証/反例/証跡。既存左右比較を維持。未探索frontier、blocked理由、根本原因、派生診断を展開。色だけで状態を区別しない。フィルタで分母を変えない。再実行、候補レビュー、EXT-153資料出力へ接続。

## 12. API/DB候補
audit.previewPlan, createPlan, start, getRun, pause, resume, cancel, queryItems, queryFindings, getAxisSummary, compareRuns, exportReport。
cursorはplan/watermark/filter/権限に束縛。pauseは新規dispatch停止、実行中jobの扱いを明示。resumeは入力/lease/版再照合。論理テーブル: audit_policy, audit_plan, audit_inventory, audit_item, audit_run, audit_finding_link, audit_frontier, audit_summary。既存実行台帳を参照。集計と結果採用の整合をtransactionで保証。

## 13. 増分・性能・安全
変更依存閉包と負の検索依存を無効化。依存不明なら保守的全量。cacheは全入力digest/engine/rule/profile/assumption/権限/waiver有効性一致のみ。全量と増分の意味結果を比較。軽量検査優先、worker/streaming/paging、solver/EDAライセンス制限。
暫定目標: 10万itemの集計済みdashboard p95 500ms、finding先頭ページp95 300ms、実行中UI応答p95 100ms。全量時間は規模・軸・engine別測定。未計測。性能達成のため検査を省略しない。
外部AI/EDA実行は明示許可。機密送信既定禁止。履歴と資料はEXT-154/153を使用。正本自動修正禁止。

## 14. 異常コード
AUD-E01 inventory_incomplete、E02 plan_cycle、E03 snapshot_mismatch、E04 unknown_applicability、E05 engine_unsupported、E06 timeout、E07 missing_result、E08 duplicate_key、E09 stale_attempt、E10 invalid_witness、E11 missing_evidence、E12 budget_exhausted、E13 permission_denied、E14 aggregation_mismatch、E15 dependency_unknown、E16 recovery_required。診断に影響範囲・再試行可否を保持。

## 15. 受入（全件未実行）
AT-155-01 原文未取得を検出、02 未分解要求保持、03 双方向孤立検出、04 条件穴、05 期待競合、06 空合法領域、07 未定義期待、08 phase違い、09 高次組合せ不足、10 bounded/unbounded区別、11 checker不足、12 vacuous、13 EDA異版、14 coverage分母差、15 CDC waiver期限、16 IP間接続矛盾、17 profile混在拒否、18 stale証跡、19 AI応答欠落再queue、20 50件で停止しない、21 独立AI一致を証明扱いしない、22 budget partial、23 既知FAILと未探索併記、24 依存blockedと独立継続、25 旧lease拒否、26 増分/全量同値、27 cache失効、28 分母不明率null、29 waiver非PASS、30 完了と適合分離、31 10万item性能、32 crash/resume、33 機密送信拒否、34 GUI原文連動、35 report集計一致、36 mutation無効評価区別。
独立goldと故障注入を用い、検出率・誤検出・未判定・人レビュー時間・計算費用を測定。実行証跡なしにPASSとしない。

## 16. 実装順と次段階
P0 既存契約対応表と重複解消、P1 inventory/plan/queue、P2 決定論的検査統合、P3 条件・時系列反証、P4 EDA/証跡、P5 独立AI、P6 GUI/出力、P7 増分/復旧/性能、P8 独立受入。
EXT-155で既存ロードマップの155までの番号を維持。文書登録を実装準備完了とみなさず、次段階は全仕様横断レビュー、正式schema/API/DDLの確定、実fixture、実装優先順位と受入ゲートの整理を推奨する。

## 17. 台帳の閉じ方と最終判定
- inventory の状態は `open/closed`、件数は `knownTotal`（確定しなければ null）。レポートのフィルタ、受理した AI 応答数、表示件数でいずれも変更しない。対象 key ごとに plan digest・現行 attempt・入力 digest の一致を確認して採用する。重複応答で処理済み件数を増やさない。遅延応答、stale 証拠、未列挙領域は現在の不適合判定の証拠に流用せず、履歴と再処理先を別表示する。
- required axis の集計では、実行済みでも checker 欠落、必要な証拠の不足、未承認の除外、必須レビュー未了、未列挙領域があれば `partial`。required axis の空 inventory は、対象無しの根拠と承認があった場合だけ `not_applicable` として閉じる。未承認は `no_targets` の警告を保持し `partial`。適用対象ゼロを PASS に数えない。
- FAIL として集計するのは現行 snapshot/profile/ルールに結び付く確定違反。AI の候補や未照合の反例は未解決として残す。妥当な waiver があっても raw FAIL 件数は保持し、同じ key を PASS に移さない。実行状態、完了、適合、資料の集計を一つの状態値で代用しない。
- 適合は、承認済み例外のない現行の確定違反があれば `nonconforming`（partial でも優先）、それ以外で partial なら `indeterminate`。全 required axis が閉じ、適用項目があり、例外付き違反だけなら `qualified`、例外も違反もなければ `scoped_conformant`。全 required axis が承認済み対象外なら `not_applicable`。適合の強さは採用済み scope に限定し、製品 sign-off は別。
- EXT-109 の現行パック選択、適用条件、waiver を再利用する。検査結果の構成・版一致を先に確認し、他 profile の結果や失効した免除を取り込まない。現行と履歴の間は UI 上も別表示。公開 API の型追加は未承認。

## 18. 最小縦断の受入
最初の比較対象は既存同期 FIFO に限定する。空・中間・Full × 読み要求 × 書き要求の12条件を同一 profile と pre-edge サンプルで列挙する。Full 同時要求の期待値（read 受理、write 拒否、post occupancy=7）は [FIFO 仕様](../../examples/sync_fifo/specs/fifo.md) の REQ-FIFO-003/007 等に基づく。以下の三つのケースを同じ分母で比較する。

| ケース | 監査で区別する結果 |
|---|---|
| 対象義務・パタンあり、独立 checker と現行実行証跡あり | この条件と観測項目についてのみ結果採用。FIFO 全体の完了とはしない |
| Full 同時要求だけパタンの対象外、期待は原文にある | AU09 の検証穴。UI 上は未検証の義務を指し、RTL 不良とは判定しない |
| パタンにはあるが write 非受理・pointer 保持等の必要観測点を証跡が欠く | AU09/AU12 の checker または証跡の不足。刺激の到達・read 成功だけで write 側を PASS にしない |

[固定受入ベクタ](../../tests/contracts/continuous-consistency-audit-vectors.json) は、集計と残作業の扱いに焦点を置く。52件中50件の応答後に残り2件を再処理対象とする対照も含む。元の36件の受入項目を置き換えない。製品実行・RTL/EDA・ブラウザ E2E は別途必要。

## 19. ロードマップ上の扱い
EXT-155 の候補仕様登録と、実装準備の完了は別。全60項目の参照先が揃った後は、[横断レビュー計画](../../docs/specification-cross-review-plan.md)と[実装準備台帳](../../docs/implementation-readiness-backlog.md)を使用する。未確定の正式 schema/API/DDL、独立した検査根拠、実データでの縦断受入を残す。M0–M2 の既存優先順位は変更せず、EXT-155 は後続の統合契約とする。
