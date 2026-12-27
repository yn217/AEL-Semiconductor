# 検証パタン→UVM/SVA/Coverage変換契約 v0.70（EXT-133候補）
## 1. 範囲
55/56/57/59/64/81、v0.43/46/50/63/66/67/69を補完。承認済み義務と型付きパタンをコード候補へ変換し、逆照合で刺激・期待・時点・観測の欠落を検出。M3限定テンプレート変換と外部compile/replay、M4 AI候補。既存MVP/schema v1不変。既存UVM環境を自動置換せず、未対応仕様からもっともらしいコードを捏造しない。
## 2. 入力と中間表現
GenerationPlan {id,revision,snapshotId,profileId,patternRef,obligationRefs,checkpointRefs,sourceDigest,environmentRef,bindingDigest,capabilityRef,templateVersion,outputPolicy,reviewRef}。VerificationIR {setup[],stimulusSteps[],observations[],checks[],coverageTargets[],termination,assumptions[],limitations[]}。StimulusStep {id,domainRef,phase,window,typedAssignments,repeat,dependencyRefs,transactionBindings}。CheckIR {id,checkpointRef,applicability,expectedPredicate,observableBindings,observationPhase,window,resetPolicy,correlationPolicy,unknownPolicy,sourceAnchorRefs}。CoverageIRは発生条件とsample eventを保持、期待predicateをcheckerの代替としない。IRの各要素に元IDと根拠span、型、符号、ビット幅を保存。DSL rule-1の同edge制限は変更せず複数edgeはTemporalContractを参照。
## 3. 変換前ゲート
対象instance、signal/interface binding、clock、reset、phase、profile、構成、合法環境、初期化、終了条件、期待値、全必須checkpointを解決。自然言語/TBD、X/Z契約未定、抽出不能の期待はneeds_inputまたはunsupported。既知二値subsetの対象でも実観測X/Zはscope逸脱として別診断しPASS根拠にしない。環境側制約とDUT側義務を分離。仕様上拒否すべき刺激をrandomize制約で除去しない。無制限stallに固定deadlineを作らない。capability manifestはtool/version、支持構文、phase観測adapter、bindingを固定し非対応を明示。生成前に型と参照を検査。
## 4. UVM Sequence/Driver
Sequenceはsetupと刺激生成、Driverは実駆動とhandshake、Monitorは実観測を担当。Sequence完了はDUT acceptanceと同義でない。固定vectorは明示割当、randomizeは戻り値と生成後の値を検査。制約solverに成功しても波形照合は必須。並行動作は承認済みclock同期・barrier・driver能力により同edgeを保証し、forkだけで同時成立を仮定しない。repeat/delayはdomain edgeで表現、任意の#delayに変換しない。既存sequence_item/sequencer型、factory override、active/passive、virtual interface、driver protocol、clocking block、driver/monitor schedulingをadapterで解決。未解決ならstub候補（実行可能扱い禁止）。reset介入と中止/再開を明示。
## 5. SVA
条件、主張、clock、binding、時点、reset、前件終端を対応づける。単一edge前件では同sampleはoverlap |->、次sampleはnonoverlap |=>。post_update/NBA値を同edgeのsampled値へ置換しない。次edgeのsampleが前edge postと同値なのは対象信号の保持・非同期更新・resetなどを含めた明示根拠があるときのみ。post→次sampleへの写像は観測義務と実行終端の追加edgeを記録。証明不能なpostは合意済みpost観測adapter/procedural checkerへ回す。同期resetのsample条件と非同期disable iffは別（取消の意味が一致する場合のみdisable）。reset義務を無効化しない。$past等は履歴有効性・初期edge・domainを検査。variable delay、qualified edge、複数domain、sequence終端、同時複数attemptの相関は正式adapterが支持する範囲のみ。assert/assume/coverを明確に分ける。assertをassumeへ変換してDUT違反を隠さない。前件の到達観測とnonvacuous結果を別収集。
## 6. Scoreboard・参照モデル
仕様から独立したexpected transitionと実観測ledgerを分離。期待受付をDUTの実acceptから生成・更新して誤受付を隠さない。実運用でactual受付を相関に使う場合も期待受付を独立比較し差分後の継続policyを明記。Transaction keyはv0.50のscope/epoch/ordinal、順序、duplicate、余分、欠落、drainを保持。比較式は幅/符号/数値誤差/X/Z policyを明示。観測のない値を0にしない。checkerの検出能力はv0.66により正常/異常対照を実行。仕様未知、曖昧な相関、clock観測未決は保留。
## 7. Functional Coverage
covergroup/cover propertyのbinを義務×条件分割×時点×資源関係から生成。単純同edge crossは承認済み軸のみ、時間順序・overlapはmonitorのsequence eventまたは対応property。ignore/illegal binは仕様と承認根拠を付け、仕様拒否期待のテストをignoreで消さない。request提示とacceptを別bin。sample eventとiffの意味を保持、分母を生成結果で縮めない。coverage hitは刺激成立の候補であってchecker passではない。
## 8. 出力・逆照合
GeneratedArtifact {id,planRef,role,path,contentDigest,templateRef,capabilityRef,sourceMapRefs,semanticDigest,status}。role=sequence/driver_adapter/monitor_adapter/assertion/scoreboard/coverage/run_manifest等。SourceMap {artifactRef,span,irRef,obligationRef,checkpointRef?,bindingRefs,sourceAnchorRefs}。名前を安定IDから安全に導出しidentifierの妥当性・衝突・予約語・escapeを検査。ユーザー文字列を任意コードやshellへ挿入しない。出力は隔離draft、対象path allowlist、既存手書きコードとの衝突診断、差分レビュー。生成後AST/IRへの逆抽出と型/時点/意味比較（v0.63/66/67）。単なる同一テンプレート由来の比較は独立意味検証ではない。コード修正で生成元が変わった場合は差分を候補へ戻し、再生成で無断上書きしない。
## 9. ゲートと完了
GenerationResult {planRef,artifactRefs,sourceMappings,unmappedCheckpointRefs,unsupportedRefs,compileRefs,semanticCheckRefs,controlRunRefs,stimulusMatchRefs,coverageRefs,reviewRef,status}。status=draft/needs_input/unsupported/partial/compiles/semantic_candidate/validated_scoped/approved/stale/error。全義務/step/checkpointを独立台帳で照合し、生成対象の一部成功を全対象完了にしない。compile/elaboration成功は意味同値ではない。実bind・構成、正常対照、異常対照、全必要観測、前件成立、実刺激一致、個別期待評価、scope/digest、独立レビューを承認ゲートにする。禁止刺激やfault mutationのcompile失敗は検出成功としない。外部simulator実行は明示許可と隔離runner、引数配列、環境allowlist、timeout、artifact保存。未実行や旧版は現行成功に集計しない。
## 10. 同期FIFO例
examples/sync_fifo/specs/fifo.md、default 32×8、REQ-FIFO-003/004/005/007。Full同時要求はpre full、sample rst_n=1/wr_en=rd_en=1。入力安定とpre flag→sample bindingが承認済みなら、限定SVA候補は次の二つ。wa拒否とra受理を別checkpointにする。
~~~systemverilog
assert property (@(posedge clk) (rst_n && full && wr_en && rd_en) |-> !wr_accept);
assert property (@(posedge clk) (rst_n && full && wr_en && rd_en) |-> rd_accept);
cover property (@(posedge clk) (rst_n && full && wr_en && rd_en));
~~~
この例は既知二値scope、clock/bind解決後の候補で実compile未実施。occupancy 8→7、write pointer保持、memory非更新、read登録応答は別CheckIR。post occupancyをこのSVAの同edge sampledに追加しない。reset edge後0は独立義務、同期resetをdisable iffだけにしない。Sequence候補はreset後8回writeの受付とfull到達を実観測し、同edge要求をdriverで実現する。Full seedによる局所試験とresetからの到達試験を区別。Full時に誤って両accept=1の合成異常でwrite拒否checkerが失敗すべき、read受理checkerだけでは不足。
## 11. UI
左に原文・条件表・時系列パタン、右に生成IR/UVM/SVA/Scoreboard/Coverageの切替。対応箇所をsource mapで相互highlight。下段に生成不能、型/phase/bind診断、未対応checkpoint、compile/対照/実刺激/coverage結果を別列表示。差分承認と実行承認を分離。階層回路図・波形へ同期移動。正式API/DDL未確定。
## 12. 受入
限定の既知二値単一sample前件・一bit信号 結果述語をSVA文字列へ変換する小規模参考試験を実施。固定sample/next-sample変換と不正入力の拒否のみ。実SystemVerilog parser/compiler、UVM生成・実行、SVA意味検証、Coverage/Scoreboard、独立oracle/GUI/DBは未実施。
