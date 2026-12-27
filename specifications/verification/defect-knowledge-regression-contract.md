# 不具合履歴・再発防止知識契約 v0.69（EXT-132候補）
## 1. 目的・範囲
62/63/65/66、v0.47/57/61/63/66/67/68を補完。不具合の発生、原因、なぜ検証で逃したか、修正・回帰試験、他IPへの水平展開を追跡する。単なるチケット一覧やAI要約では完了としない。M2手動登録・関連表示、M3決定論的履歴/適用判定・回帰義務、M4 AI検索・知識候補。既存MVP/schema v1不変。
## 2. 不具合・発生・原因の分離
DefectRecord {id,revision,projectRef,title,classification,severity,owner,occurrenceRefs,causeRefs,escapeRefs,actionRefs,relatedDefectRefs,lifecycle,reviewRefs}。Occurrence {id,defectRef,snapshotId,profileId,ipReleaseRef,instanceRef,runRef,checkpointRef,failureSignatureRef,firstObservedMismatchRef,originalTraceRef,minimizedTraceRef?,sourceRefs,origin}。origin=simulation/formal/emulation/silicon/review/synthetic/other。実測、推定、合成例を混同しない。manifestがない過去資料も登録できるが、再現検証済みにはしない。原因仮説の一致と発生署名の一致は別。
CauseRecord {id,defectRef,layer,mechanismRef,conditionRefs,evidenceRefs,counterEvidenceRefs,missingEvidenceRefs,state,reviewRef}。layer=spec/architecture/rtl/cdc/rdc/clock/power/physical/fw/testbench/checker/constraint/integration/tool/other/unknown。複合原因は複数登録。escape原因は別EscapeRecordでmissing_requirement/missing_condition/missing_stimulus/missing_observation/weak_checker/coverage_misinterpretation/waiver/infra/unknown等を記録。原因未確定を仕様不良またはRTL不良へ強制分類しない。
## 3. 再現・因果・重複
v0.68の署名・再生結果を使用し、原traceと縮約traceをimmutableで保存。異なるseed、revision、instanceで発生したものは別Occurrence。症状、ログ文字列、module名、類似度が一致しても同一原因ではない。DuplicateProposal {leftRef,rightRef,relation,matchedEvidenceRefs,conflictingEvidenceRefs,reason,reviewRef}。relation=same_defect_candidate/related_mechanism/similar_symptom/independent/unknown。same_defectは原因の同一性と影響範囲を確認して承認し、元ID・発生証跡はaliasとして保持。重複候補を閉鎖・削除しない。相互aliasの循環禁止。追加証拠で別原因なら分離履歴を登録。
## 4. 修正・状態遷移
Defect lifecycle=open→triage→investigating→fix_proposed→fix_verified→closed。reopened/dismissed/duplicateは明示決定と履歴を要求。root cause confidenceと修正状態を別管理。Action {id,defectRef,kind,owner,targetRefs,requiredEvidenceRefs,acceptanceRefs,scopeDigest,status,reviewRef}。kind=spec_clarification/rtl_fix/tb_fix/checker_fix/constraint_fix/design_rule/regression/horizontal_review/other。一時回避と恒久対策を区別。修正commitはリンクのみで完了不可。承認済み原因又は理由付き原因未確定例外、対象版での目標再現試験・対照試験、修正後の必要checkpoint、刺激一致、Checker妥当性、影響回帰、escape対策、必須Action完了、人承認をclosure gateとする。非再現は修正確認の代替ではない。未実行、stale、timeout、未判定をPASSにしない。確認不能・例外は通常closedと区別し、承認範囲・期限を保存。
## 5. 再発防止知識
DefectLesson {id,revision,sourceDefectRef,mechanism,applicabilityPredicateRefs,requiredFacts,exclusionPredicateRefs,obligationTemplates,designRuleCandidates,verificationViewpointRefs,sourceRefs,limitations,reviewState,accessPolicyRef}。原不具合の条件・期待・観測・時点・資源関係を一般化し、IP固有名や値を抽象化。抽象化の妥当性と適用限界を明記。機構例: Full時の同edge誤bypass、release前reuse、backpressure中のpayload書換、reset後旧epoch応答、CDC reconvergence。原文で禁止/許容が違うIPに元期待を流用しない。仕様未定義なら仕様質問、仕様確定で不足なら検証義務候補。AI生成lessonは人承認まで候補扱い。生の顧客情報や非公開RTL/波形を他projectへ無断転用しない。
## 6. 水平展開
ApplicabilityTask {lessonRef,lessonRevision,targetProjectRef,targetIpReleaseRef,instanceRef,profileId,snapshotId,factsDigest,scopeDigest}。承認済み機構と対象の該当性を型付き述語で評価。result=applicable_candidate/not_applicable_candidate/unknown/conflict/not_run/stale。必要情報欠落はunknown、矛盾はconflict。falseが根拠付きでも除外の自動承認はしない。lessonのアクセス権を先に確認し未許可対象へ内容送信・索引露出しない。対象一覧はrelease/profile/instance粒度、製品共通IPとoverlayを区別。pin済み旧版を最新版と混同しない。全文/構造/意味検索は候補抽出のみ、検索上位だけで全IP確認済みとしない。
## 7. 義務の具体化・回帰
対象IP原文から期待、guard、resource identity、clock、phase、reset、parameter、合法刺激を解決。Lessonの観点をObligation候補とし必要checkpointを分解。相似例: Fullと0 creditは境界資源の競合として候補化できるが、同edge返却の優先規則は各仕様に従う。新規/既存義務対応をv0.63/66/67で検査し見逃し防止。原不具合の旧版FAILを新IPの現行FAIL/PASSへ転用しない。回帰候補は対象版で実行。共通テンプレートと具体pattern、実行証跡を分離。回帰failが同署名・同根拠なら再発候補、別原因は新規defectまたは関連候補。closedのまま新発生を隠さずreopened proposalを登録。別製品での再発は発生単位で影響判定。
## 8. 履歴と鮮度
DefectEvent {id,defectRef,seq,expectedRevision,actorRef,kind,artifactRefs,reason,previousEventRef,recordedAt}。既存eventは改変せず訂正event追加、revision CASで競合を拒否。importはnamespace+外部ID+digestで冪等。同ID異digestは版解決または競合。cause/lesson/対象仕様/RTL/TB/frame条件の変更で関連判断・現行回帰証跡をstaleへ、過去発生・旧判定は保持。期限付きwaiverはv0.61と同様に自動継承しない。閉鎖後の新版未検証を「再発なし」としない。状態と証跡鮮度を直交表示。
## 9. 完了・指標
不具合単位の修正確認とlesson単位の水平展開を独立管理。対象一覧の既知分母、適用候補、承認済み非適用、未判定、義務未作成、計画済、実行済、合格、再発、staleを独立集計。未取得対象の分母はnull。件数・原因分類別・流出工程別の集計は発生数とdefect数を分離しaliasの二重計上を防止。確認済み再発率の分母は承認済み観測対象と期間を固定し、未測定を0にしない。閉鎖数や起票数だけを品質指標にしない。
## 10. UI
不具合一覧、発生履歴、根本原因候補/反証、escape原因、修正前後と原波形/縮約波形、回帰義務、水平展開Matrix（lesson×IP release/profile/instance）を参照IDで連動。原文・RTL・Checker・波形を左右比較、固定階層回路図に該当資源highlight。対象条件と不一致理由、承認状態、証跡版を表示。未判定と非適用を色だけで区別しない。過去版の表示を保持。API/DDL/権限実装は別レビュー。
## 11. FIFO合成例
examples/sync_fifo/specs/fifo.md REQ-FIFO-003/004/005/007のdefault 32×8。仮想故障はFull同時read/writeで誤write受付。症状はwa=1、期待wa=0、ra=1、post occupancy=7。原因候補はpre fullでなく同edge空き発生を用いた受付判定。escape候補はFull時write単独のみの検証、または受付観測欠落。v0.68の9 edge合成再現を関連づける。修正後はFull同時刺激・受付、pointer/memory非更新、occupancy、応答を別checkpointで再評価。別FIFOで明示bypass許容なら同じ期待を強制しない。NoC credit=0同edge返却＋送信は別仕様確認候補。これらは実製品の既知不具合ではない。
## 12. 受入
有限の合成判定ベクタ24件で閉鎖ゲート、適用性、再起票候補の簡易分類を確認。参考実装の適用性は全fact解決を要求する保守的AND限定。履歴の重複・永続化は未試験。実Git issue、実RTL、外部tool、独立人承認、semantic predicate engine、DB/UI未実施。
