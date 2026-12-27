# v0.90 統合データモデル・状態射影契約
候補仕様。19、02、combination-record-contract、round2を照合。既存schema v1は変更しない。XREV2-006〜010/014/017への解決候補であり閉鎖ではない。

## 1. 正本の所有権
|分類|型|所有者|
|---|---|---|
|設定|Project, Profile|project manifest|
|既存10 kind|Requirement, Component, Artifact, Anchor, VerificationObligation, VerificationPattern, Trace, Review, Waiver, EvidenceRun|既存sidecar|
|追加組合せ|DecisionTable, OperationDefinition, InteractionCase, ExplorationPlan, GapRecord, GapAction|候補sidecar|
|手動カタログ|追加4 kind|combination-catalog-contractと候補schemaを次回機械照合|
|実行|Run, Item, Attempt, Dependency, Request|永続作業DB|
|履歴|OperationEvent, ChangeSet, Checkpoint|履歴台帳|
|派生|CaseEvaluation, Diagnostic, AuditSummary, TraceIndex|再生成可能な索引|
|外部|RTL, 原文, EDA log, waveform|原本artifact|
Snapshotは固定manifestと参照版の集合。Project/Profileをrecord kindに追加しない。AuditFindingは既存診断/証跡への参照を持ち独立したPASS正本を作らない。Reportは固定集計の出力物。

## 2. 共通参照型（論理型、wire形式ではない）
RecordRef={projectId,recordId,expectedKind?}。
VersionRef={recordRef,revision,semanticDigest}。
FieldRef={recordRef,fieldId,fieldKind?}。
Context={projectId,snapshotId,profileId,instancePath?}。
ArtifactVersion={artifactId,contentDigest,snapshotId}。
EvidenceRef={runId,patternId,checkpointId,artifactRefs,inputDigest}。
既存wireのTrace.from/to={id,fieldId?}を変更しない。project/contextは外側から解決。kind/fieldKindはCoreで検証。instancePathはsegment配列。M2手動階層とM3 elaborated instanceを区別。欠損参照を別profileで補完しない。
Requirement→acceptance→Obligation→Pattern/checkpoint→EvidenceRun.resultを独立した多対多関係として管理。Requirement→Trace→Artifact/Anchorは別経路。逆引きは派生。Reviewは対象版と意味digestを承認し、EvidenceRunのPASSを生成しない。

## 3. IDとdigest
record IDはproject一意・再利用禁止。field IDは親と既存kind規則に従う。Pattern内全field ID一意を維持。組合せ局所IDは親+種別+ID。DecisionCaseのDC-大文字hex、ICKEY-1:小文字hexは既存候補を保持。semanticKeyは重複候補で正本IDではない。
rawDigest=原本生byte SHA256、recordDigest=正規化record、semanticDigest=型別意味射影、evaluationDigest=条件/期待/観測/依存、inputDigest=実行入力manifest。汎用digestは64桁小文字hex。既存DC/ICKEYは専用codec例外。AuditItemは新規名前空間とversionを付与する候補、正式vector前に採用しない。
表示順・行移動だけで意味digestを変更しないのは型別に根拠がある場合のみ。配列を無条件sortしない。数値正規化は19の残作業。任意精度整数は10進文字列、bitsは幅と01xzを保持。未対応Unicode surrogate、重複キー、NaN拒否。rawとsemanticを代用しない。

## 4. 状態軸
|軸|論理値候補|由来|
|---|---|---|
|resolution|resolved/ambiguous/missing/unsupported|resolver|
|specification|defined/undefined/unknown/conflict|承認済み期待とGap|
|applicability|applicable/NA/undecided|既存19と有効Review|
|reachability|reachable/unreachable/unknown|証明範囲付き結果|
|stimulusLegality|legal/illegal/unknown|仕様条件|
|execution|not_run/queued/running/completed/failed/canceled/blocked|実行台帳|
|verdict|pass/fail/inconclusive/unknown|checker/検査証跡|
|freshness|current/stale/unknown|依存digest|
|review|proposed/approved/rejected/stale/conflict|Review chain|
|enumeration|complete/partial/unknown|frontier|
|exception|none/waived/invalid|Waiver|
|conformance|conformant/nonconforming/qualified/unknown|scope付き集計|
論理値は既存wire enumを置換しない。02の検証実行状態staleはfreshnessへの射影、not_runはexecutionへの射影。既存pass/failは有効証跡がある場合のみverdictへ射影。元値を保持。未対応値はunknown+診断。lifecycle=approvedだけではreview approvedにしない。undefinedとunknown、禁止刺激とNA、到達不能とNAを混同しない。

## 5. 現行結果の射影
入力: scope, obligation, applicability, evidence, review, waiver, dependencies。
出力: rawVerdict, currentVerdict, freshness, applicability, exception, reasonRefs。
適用性未決→集計未決。承認済みNA→対象外。証跡なし→not_runまたはunknown（実行記録による）。証跡synthetic→DEMO、実績除外。digest不一致→stale、旧rawVerdict保存、currentVerdict=unknown。現行有効FAIL→fail、waiverがあってもraw/current verdictをpassにしない。現行有効PASS→pass。checker無効、vacuity未解決、結果競合はunknown/inconclusive。複数runを勝手に合成しない。
リンク承認と検証判定は別集計。Gap resolvedはDUT PASSではない。Audit execution completeはassessment/review/conformance完了とは別。

## 6. 集計
Metric={metricId,scopeDigest,unit,knownTotal?,counts,frontierRef?,policyDigest}。
unitはrequirement/obligation/checkpoint/auditItem/coverageBin等。異なるunitを合算しない。分母未知はnull、既知0は率null。適用未決は別表示し全体完了を阻止。NAは承認済みのみ除外。waivedはPASSに加えない。現行FAILかつwaivedは判定軸と例外軸で各1件、同じ排他bucketへ二重加算しない。
例: 適用100、現行pass80、fail5（うちwaived2）、stale5、not_run5、unknown5。PASS率80/100、例外2は補助集計。旧pass5を加えない。監査itemと義務は別分母。scope内適合は製品signoffでない。

## 7. 変更・失効
変更の依存閉包に正の参照と負の検索依存を含める。意味変更→関連評価・Review・Evidenceを個別再照合。期待変更はcase ID維持、evaluationDigest更新。identity変更は新ID候補と置換履歴。依存不明は保守的stale。旧版は閲覧可、現行編集不可。復元で旧承認を無条件復活させない。

## 8. Core処理順
安全path→形式schema→ID/参照/profile→anchor→意味/時系列→Review/Waiver→Evidence→状態射影→集計。失敗レコードを正常集合に混ぜず診断と未確認範囲を保持。UI/API/Reportは同一Core射影を使用。派生DBから正本へ逆書込禁止。

## 9. 受入候補（未実行）
DM-AT-01 既存10 kind互換、02 追加候補の旧loader拒否、03 project ID重複、04 field局所ID、05 profile不一致、06 anchor移動、07 意味変更失効、08 DC identity固定、09 IC semanticKey重複非削除、10 期待変更とID維持、11 4-state値、12 任意精度整数、13 不正Unicode、14 lifecycle自己申告拒否、15 Review分岐、16 NA未承認、17 禁止刺激とNA分離、18 stale PASS、19 DEMO除外、20 checker無効、21 複数run競合、22 waiver非PASS、23 分母未知、24 分母0、25 異unit合算拒否、26 Gap resolved非PASS、27 audit完了非signoff、28 増分/全量射影同値、29 UI/report集計一致、30 旧snapshot誤編集拒否。
既存fixture/runnerと対応付け、正常対照・故障注入・独立期待値を用意する。実行証跡なしにPASSとしない。

## 10. 残作業
候補schemaの全field照合、追加4 kindの正式名称と参照、全enum変換表、canonical vector、Review対象union、migration、API/DDL同期、独立レビューが必要。次はv0.91 API統合候補。MVP M0〜M2を維持し後続拡張を必須化しない。既存ファイル・機械契約は変更していない。
