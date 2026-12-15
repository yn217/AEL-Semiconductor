# 検証項目生成漏れ反証探索契約 v0.63（EXT-126候補）
## 1. 範囲
24/81/83/v0.31を補完。M3決定論的探索、M4独立AI。既存MVP/schema v1不変。未知仕様の不存在は証明しない。
## 2. 入力
RefutationScope {snapshotId,profileId,sourceInventoryDigest,obligationDigest,partitionDigest,patternDigest,checkpointDigest,assumptionDigest,bounds,engineVersion}。Probe {id,obligationRef,viewpointRef,conditionRef,observableRef,phase,expectedRef,sourceRefs}。原文未取得、未分解要求、適用未決、期待TBDを別queueに登録。RTLから期待を捏造しない。
## 3. 条件差分
義務ごとに合法環境 E、適用条件 C、既存承認済みcheckpointの意味的充足領域 H_i を定義。探索式 E∧C∧¬(H_1∨...∨H_n)。Hは刺激条件だけでなく対象observable、期待、phase、checkerの検出義務が一致する領域。条件未記述や未承認mappingをHに含めない。候補mappingが未解決の場合、SATは不足候補であり確定不足ではない。E∧Cの充足可能性を先に検査し空集合を網羅合格にしない。SATは局所反例、到達性は別。UNSATは定義済みscope限定。timeout/unsupported/unknownは未判定。有限時間展開はboundを保持。複数checkpoint必須の義務は各々の不足を探索し、刺激のunionで代替しない。
## 4. 探索
17観点IDと条件分割を再利用。条件反転、端点前後、同時要求、保持、副作用、優先順位、reset/error、資源identity、時点、構成を展開。条件の独立性を仮定せず制約付き積を生成。高次組合せをpairwiseで完了扱いしない。条件分割は期待が同じだけで統合せず観測・副作用・到達性も確認。未定義期待は仕様gapへ、定義済み期待でパタン不足は検証gapへ。
## 5. 反例と候補
GapWitness {probeRef,scopeDigest,assignment,traceRef?,missingCheckpointRefs,reachabilityStatus,solverStatus,sourceRefs,limitations}。assignmentは型付き値、X/Zを0へ変換しない。反例の縮小は合法性・不足条件を保持し、最小性は証明時のみ主張。到達不能証明は同一scopeで承認後除外。既存pattern修正/新pattern/仕様質問/対応レビューを区別。生成候補は81の形式・根拠検査と人承認を通す。
## 6. Mutation
MutationProbe {id,obligationRef,operator,locationRef,baselineDigest,mutantDigest,expectedDetectionRefs}。条件反転、境界ずれ、優先順位交換、保持削除、誤更新、時点ずれを候補化。baselineとmutantを同一刺激・checkerで比較。baseline FAILは無効評価、mutantのcompile失敗は検出成功に数えない。killed/survived/equivalent_proven/invalid/unknown/not_runを区別。survivedは刺激未到達、checker不足、等価候補、実行不完全を切り分け。mutation scoreは未知仕様の網羅性ではない。正本を変更せず隔離環境で実行。
## 7. 独立AIと永続queue
A/Bは同じ原文scopeを独立に読み、初回は相手候補を見せない。差分と和集合をレビューし一致を正しさの証明にしない。Coreが対象キーを管理、AIの50件停止を終了条件にしない。WorkItemはprobe/scope/attempt/cursor/status/resultRefsを保存、部分応答の欠落キーを再queue。budget停止はpartial。承認後Hを再構成して再探索。新観点は分母改訂と旧結果staleを伴う。
## 8. 完了
原文取得、義務適用判断、条件列挙、反証評価、候補レビュー、計画充足を独立集計。既知scopeの全probeで不足なし又は承認済み非適用、未判定なし、cursor消化を scoped_plan_complete の必要条件とする。実行PASSやsignoffとは別。未知分母は率null。反例件数0だけでは完了不可。
## 9. FIFO fixture
REQ-FIFO-007の12条件（empty/middle/full×wr_en×rd_en）を使用。full同時要求を除いた11条件では full,wr=1,rd=1 が不足。期待はwr_accept=0,rd_accept=1,post occupancy=7（DEPTH8）。REQ-FIFO-003/006のwrite pointer保持・memory非更新、008のread応答は独立checkpoint。受付とoccupancyのみ検査しても保持義務は未充足。resetは005の別義務、X/ZはTBD。12条件は全FIFO網羅を意味しない。middleは代表値4でscalar試験、全occupancy/到達性は未実行。
## 10. UI
義務別の未網羅条件、反例、既存pattern、欠落checkpoint、原文、到達性、solver範囲を同期表示。生成候補と承認を分離。正式schema/API/DDL未確定。
