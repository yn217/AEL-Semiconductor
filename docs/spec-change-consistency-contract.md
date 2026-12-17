# v0.88 仕様変更整合性検査（EXT-103候補）
## 1. 目的・境界
仕様変更を起点にRTL、検証、真理値表、動作系列、SVA、他IP、EDA、図、AI判断への影響を検出する。EXT-124のECO、EXT-143依存、EXT-145検査、EXT-154履歴を再利用。仕様正本とRTLの変更は別承認。M0–M2および正式schema/API/DDLを変更しない。
## 2. 論理データ契約
SpecChange {id,baseSnapshot,targetSnapshot,profileRefs,oldRequirementRefs,newRequirementRefs,semanticDeltaRefs,authorRef,reason,approvalRefs}。
SemanticDelta {id,oldRef,newRef,kind,oldPredicate,newPredicate,oldExpectation,newExpectation,clockDomain,phase,scope, mappingState,sourceAnchors}。
ImpactRecord {changeRef,targetRef,profileRef,instanceRef,dependencyPaths,certainty,requiredActions,oldEvidenceRefs,newEvidenceRefs,reviewState}。
RevalidationPlan {id,changeDigest,scopeDigest,obligationRefs,mandatoryChecks,blockedRefs,policyDigest,leaseEpoch}。
stable IDと版を区別。分割・統合・削除・renameは多対多対応。曖昧な対応を自動確定しない。
## 3. 意味差分
分類: 文言のみ候補、適用条件、期待値、禁止条件、優先順位、受付条件、状態遷移、時間/latency、bit幅/符号、reset、clock、parameter、interface、性能、削除/追加、未解析。文言のみでも意味同一性の根拠がなければunknown。単位、4-state、pre/post、sampling edge、instance/profileを固定。
共通入力領域Eで旧新条件C0/C1を比較。E∧C1∧¬C0は適用追加、E∧C0∧¬C1は適用削除、E∧C0∧C1∧(F0≠F1)は期待差候補（Fは同じ観測点の決定的期待値の場合）。非決定的仕様は許容trace集合の双方向差を使う。SATは候補、到達性は別検査。UNSATは仮定・bound内のみ。unknownを同一としない。未定義とdon't careと禁止を区別。
## 4. 影響探索
旧新依存graphの和集合から変更起点を展開。削除辺、逆参照、条件依存、未解決参照、query scope（旧版で0件の検索も含む）を追跡。辺種別: implements, verifies, observes, assumes, guarantees, derives, renders, measures, cites, approves。方向は辺種別ごとに定義し単純な全方向探索にしない。SCCはvisited管理、bit sliceとguardを保持。guard不明は保守的に含む。blackbox、欠損、budget終了はfrontierとして残す。直接/間接/可能性/未判定/影響なし証明済みを区別。閉包不完全なら影響なしを確定しない。
## 5. 対象別処理
|対象|再評価|
|---|---|
|RTL|条件式、状態、pointer、memory、幅、clock/reset、上位接続|
|検証パタン|刺激、期待、境界、負例、同時動作、到達性|
|SVA/Checker|sampling、disable、vacuity、期待、独立Oracle|
|真理値表|追加/削除条件、重複、穴、未定義、分母|
|動作組合せ|cycle、イベント順序、並行、資源競合、探索bound|
|他IP|assumption/guarantee、backpressure、credit、latency|
|EDA|run条件、制約、対象義務、証跡鮮度|
|図/波形|元図digest、overlay、期待波形と観測波形の区別|
|AI判断|質問context、依存digest、旧回答保持、再質問候補|
|承認|適用範囲と版、waiver、再承認要否|
## 6. FIFO具体例
DEPTH=8、旧仕様Full同時read/writeはreadのみ受付、post occupancy=7。新仕様で両方受付ならpost occupancy=8、write pointer更新、memory書込み、read pointer更新、同一address衝突時のread dataは個別仕様を要求。旧FULL-REJECT checkerをそのまま合格条件にしない。full単独write拒否は共通義務として残す。上位ready、連続Full、wrap、reset同時、read latency、出力順序も探索。新仕様にmemory collision方針がなければTBDとしRTLから決めない。
## 7. 再検証と証跡
義務全集合を旧新で比較しadded/removed/changed/unchanged/unmappedを分類。削除は根拠と承認を要求し過去証跡を保持。変更影響のある旧PASSは現行PASSに数えない。再利用は意味射影、依存閉包、profile、checker、刺激、実行条件の同一性を確認した候補のみ。未判定はrerunまたはblocked。必須義務を時間予算やpairwiseで省略しない。AI提案、仕様承認、実装変更、検証実行、リリース承認を独立管理。
## 8. 処理・競合
draft→diff_ready→impact_ready→reviewed→revalidation_pending→checked→eligible。unknown/partial/blocked/stale/cancelledを独立表示。base/target snapshotとpolicyを固定。新変更でheadが進めば再計算、旧lease公開拒否。stagingで参照とscopeを検証し原子的公開。仕様変更を検知してもRTLやSVAを無断修正しない。外部Git変更は観測として記録。
## 9. GUI
既存左右比較と関連線を維持。旧新仕様差分、意味差分、影響対象一覧、根拠経路、未解析範囲を表示。対象選択でRTL/検証/SVAの該当範囲へジャンプ。AI判断右/下ドックで旧回答と再評価候補を区別。関連線は選択経路を強調し未解決端点を明示。UI全面刷新は対象外。承認前に影響範囲・再検証義務・未決事項を確認。
## 10. 性能・API候補
specChange.preview, getDelta, getImpact, getFrontier, planRevalidation, compareEvidence, proposeResolution。cache keyは旧新digest、profile、graph/rule/engine版、scope。旧新逆索引、SCC、増分探索、lazy pagingを利用。完全再計算との一致を検査。100/1000/10000要求、100万RTL行で時間、RSS、frontier、UI応答を測定。既存性能目標を参照し実測前に達成を主張しない。
## 11. 受入試験（未実行）
AT-103-01 文言のみ候補、02 意味変更、03 適用追加、04 適用削除、05 期待差、06 未定義、07 4-state差、08 cycle差、09 単位差、10 分割統合、11 rename曖昧、12 削除辺、13 旧検索0件、14 SCC、15 guard不明、16 blackbox、17 budget打切り、18 FIFO同時受付、19 memory collision未定義、20 共通義務保持、21 上位backpressure、22 profile差、23 stale PASS、24 checker変更、25 waiver再承認、26 AI回答旧版化、27 旧lease、28 head競合、29 原本無断変更拒否、30 関連線ジャンプ、31 増分/全体一致、32 大規模性能、33 非決定的許容集合差、34 bounded証明の範囲表示。
正式schema/API/DDL、実装、実RTL/SMT/EDA、受入試験は未実施。
