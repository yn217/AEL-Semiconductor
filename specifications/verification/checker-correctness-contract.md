# Checker正当性・検出能力評価契約 v0.66（EXT-129候補）
## 1. 範囲
59/82、v0.34/46/63/65を補完。検証項目が存在してもCheckerが仕様違反を検出できるとは限らない。SVA、UVM scoreboard/reference model、procedural check、formal propertyを対象。M3限定意味比較・対照実行、M4 AIは候補抽出。既存MVP/schema v1不変。
## 2. 入力と独立性
CheckerAssessment {id,snapshotId,profileId,obligationRef,checkpointRef,checkerRef,checkerDigest,bindingDigest,oracleRef,oracleDigest,sourceAnchorRefs,assumptionRefs,observationContractRef,toolSemanticsRef,scopeDigest,bounds}。Checkerの対象instance、compile define、parameter、bind、clock、sampling、reset、enable、終端処理、型、符号、比較演算子を固定。参照Oracleは承認された原文と独立した状態・入力から期待を計算し、DUTのactual値やCheckerの結果で期待を更新しない。AI由来でも独立性や正当性を自動認定しない。Oracleが未承認、仕様未定義、観測欠落ならunknown。
## 3. 二方向の意味比較
承認された環境・観測可能範囲E、仕様上の適用条件A、仕様違反述語 V、Checkerの実際の違反報告 F を独立構成する。正常系は E∧A∧¬V、異常系は E∧A∧V。見逃し探索 E∧A∧V∧¬F、誤検出探索 E∧A∧¬V∧F。適用外での不当報告 E∧¬A∧F はscope契約が非適用時非報告を要求するとき別探索。Fにはtrigger、disable、binding、時間窓、観測、比較、report経路を含める。無効・未完了・欠落を¬F（正常合格）に変換しない。式化可能な二値・全観測・終端済み領域のみSMT比較し、不完全領域は別保留。E∧Aの充足性、前件成立可能性、正常/異常対照の構築可能性を検査し、空領域を合格にしない。
## 4. 観測と時点
v0.46のpre/sample/post、domain、local edge、transaction/epochを使用。post期待を同edge sampledと比較しない。SVAのimplication基準edge、disable iffの実際のsemantics、overlap、窓終端、vacuous、pending、disabled、0 attemptを59に従い別管理。同期resetの仕様義務（例えばreset edge後0）をdisableにより全て消してはならない。UVM monitorのrace、遅延、drop/duplicate、ID誤相関、compare mask、X/Z処理、scoreboard drain、error severity抑止を独立確認。エラー報告の消失をChecker成功にしない。未対応tool semanticsはunknown。
## 5. 対照試験
NormalControl は仕様適合traceでpassを期待。NegativeControl は単一の観測違反を注入し、指定checkpointのfailと最初の違反位置を期待。別checkpointの失敗やcompile crashで検出成功にしない。実RTL mutationと観測trace改変、Checker自身のmutation（条件反転・前件狭窄・比較欠落・時点ずれ・reset過剰disable・誤instance・報告抑止）を分離。trace改変はChecker入力の評価でありRTL故障検出の実証ではない。非法刺激の拒否義務を環境違反として捨てない。正常/異常対照を同じscope/実行設定で実施し、正常対照FAILの場合も不整合として記録する。
## 6. 検査結果
AssessmentResult {assessmentRef,caseRef,oracleVerdict,checkerVerdict,status,expectedDetectionRefs,observedDetectionRefs,firstMismatchRef,traceRef,limitations}。oracleVerdict=conformant/violating/not_applicable/unknown、checkerVerdict=pass/fail/vacuous/disabled/pending/unobserved/error。status=correct_accept/correct_reject/false_negative/false_positive/inconclusive/not_applicable/error/not_run/stale。oracle違反をpass/vacuous/disabled等で見逃した場合、全必要観測と実行終端、報告経路が確認済みであればfalse_negative、欠落・未終端ならinconclusive。failでも目的checkpoint/phaseが一致しなければ正当検出とはしない。NA時の報告は契約に従い別判定。
## 7. 範囲と完了
正当性、仕様義務の計画充足、DUTの検証結果、実刺激到達性は独立軸。既定scope内のfalse_negative/false_positiveが1件でも未解決ならChecker承認不可。有限対照が全数成功しても非有界同値を主張しない。証明付き同値はv0.65と同一scopeのモデル、仮定、到達範囲、観測時点、非空性、独立検査を要する。実装を変えたら旧結果stale。集計は対照候補数、実行数、正当検出数、誤検出、見逃し、保留、未実行を別表示。正常と異常の分母を混ぜない。unknown分母はnull。Checkerのpass率を仕様網羅率にしない。
## 8. FIFO例
examples/sync_fifo/specs/fifo.md REQ-FIFO-002/003/004/005/006/007/008。Fullで同時write/readはwrite受付0、read受付1、occupancy 8→7。Empty同時要求はwrite受付1、read受付0、0→1。中間同時は両受理でoccupancy不変。occupancy比較だけのCheckerはFullで誤って両受付した観測、pointer誤更新、誤データ、rd_valid欠落を見逃し得る。read受理時post登録と次edge外部sampleを区別。resetは受付0、occupancy/pointer/rd_valid/rd_data=0、物理memory clear不要。比較対象を未定義値へ広げない。非受理readのrd_data保持は内部状態観測義務として区別。X/Zと他構成はTBD。
## 9. GUI
Checkpoint詳細を左右比較（原文・期待式／実Checker・bind）し、下段に入力・期待・実観測・Checker判定の時系列、trigger/disableの原因、誤検出・見逃し反例を表示。Operation Matrixから該当checkpointに遷移可能。Checker正当性とDUT結果を色・文字で別表示し、不得手な義務・未観測を一覧化。固定階層回路図と原文を同期。正式schema/API/DDL未確定。
## 10. 受入
固定観測traceに対する小規模JS評価は候補仕様の局所対照のみ。実SVA/UVM checker、RTL mutation、SMT意味比較、tool report、独立人承認、GUI/DBは未実施。手書きgoldは正式独立Oracleではない。
