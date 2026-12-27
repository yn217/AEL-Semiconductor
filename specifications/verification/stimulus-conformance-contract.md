# 実刺激一致・動作発生証跡契約 v0.67（EXT-130候補）
## 1. 範囲
34/56/74、v0.46/50/64/65/66を補完。検証計画の存在、Sequence実行、DUT入力提示、対象状態、handshake成立、期待評価を別管理する。M3の証跡取込・決定論的照合、M4 AIによる不足候補。既存MVP/schema v1不変。テストランのPASSやcoverage hitだけで計画刺激が成立したと認定しない。
## 2. 証跡の階層
PatternIntent（承認済み計画）→SequenceItem（randomize後の要求）→DriverIntent（実駆動要求）→DutInputObservation（DUT境界のsample）→OperationObservation（状態・受付・完了）→CheckpointEvidence（期待照合）。階層間は別ID・別時点で紐付ける。SequenceItem数とDUT受付数は等しいと仮定しない。driverのログやmonitorの自己申告だけではDUT境界を保証しない。観測のbinding、サンプリング、欠落区間、信頼性を記録する。波形とmonitor不一致は証跡競合として保留。
## 3. データ契約
StimulusMatchPlan {id,revision,patternRef,caseRef,profileId,snapshotId,scopeDigest,instanceRef,anchor,preconditions[],steps[],relations[],observationBindings[],extraPolicy,terminationPolicy,reviewRef}。Step {id,occurrenceRef,kind,domainRef,phase,window,requiredInputs,payloadPredicates,resourceRelations,repeat,dependsOn[]}。kind=drive/present/accept/complete等。requiredInputsは型付き式、mask/don't-careは明示承認。入力の未指定は計画上の自由度、観測欠落とは異なる。DutObservation {runId,eventRef,instanceRef,observableRef,value,sourceRef,sourceDigest,bindingDigest,quality}。Correlation {sequenceRef,itemRef,driverRef,observationRefs,transactionRef,method,confidence,reviewRef}。実行manifestにRTL/TB/config/seed/tool版・全artifact digest、観測範囲を固定。seedだけを再現証跡にしない。
## 4. 時点・照合
v0.46のlocal edge/pre_sample/sampled/post_updateを使用。同期reset edgeとasync disableを同一視しない。anchorは承認されたreset完了、特定step、trigger等の実観測を根拠に確定。実ログの順序や同じ時刻という理由だけで別domainの同edgeにしない。offsetはdomain内のedge差、異domainは承認済み共通tick/因果モデル。固定cycle、inclusive window、qualified_edges、部分順序、重複、repeatの各回を区別。時間制約を満たす候補mappingを列挙し、一対一消費を基本とする（同時複数観測の共有は明示）。一つの発生で複数repeatを充足させない。同一IDの再利用はinstance/channel/epoch/ordinalで分離。複数解で対象checkpointへの帰属が変わればambiguous、勝手に最初の解を採用しない。変わらなければ同値根拠を記録。timeoutはunknown。
## 5. 状態・DUT結果との分離
前提は実pre観測又は独立検証済みprefixから照合。期待状態そのものを実状態へ代入しない。Fullでwrite/readを提示しただけならFull同時要求の刺激成立、誤acceptがあればDUT期待FAILであり刺激未成立にしない。対して「accept後にBを提示する」等の後続phase前提は実accept確認が必要。予定した動作を成立させないDUT不具合は前段のFAILと後段未到達を別記。刺激合法性、仕様モデル到達性、実到達、Checker正当性、checkpoint判定を独立軸。禁止動作の拒否試験で非法要求を観測したこと自体をテスト失敗にしない。
## 6. 存在・不在
必要window内の明示観測で一致を証明。存在しないことの断定には当該bindingで全windowを観測した証跡と時点確定が必要。欠落、X/Z（仕様未定義）、clock停止で窓未終了、途中trace、未解決階層、staleは別分類。不一致を探すために任意の開始edgeへずらさない。strict planでは許可していない追加刺激・回数・順序を検査。allow_extraは明示された対象scopeに限定、他instance/他channelは別対象。入力自由度と禁止事項の混同を避ける。追加刺激が前提・期待に影響する場合は別診断。
## 7. 結果
StimulusMatchResult {planRef,runRef,scopeDigest,anchorRef,stepMappings,preconditionStatus,inputStatus,operationStatus,extraStatus,correlationStatus,status,firstMismatchRef,missingObservationRefs,unmatchedSteps,pendingSteps,alternativeMappings,limitations}。status=matched/mismatch/precondition_not_met/pending/unknown/ambiguous/conflict/error/not_run/stale。必要な既知不一致は欠落が別に存在しても保持する（集約状態と個別診断を分離）。全必須前提、入力、時間、回数、追加制約が確認できた時のみ入力matched。operationの成立が必須のstepは対応axisも必要。run PASSは証跡の代替不可。複数runからstepを寄せ集めて単一の連続シナリオの成立を主張しない。全体は計画数、入力一致数、動作成立数、評価数、合格数、保留、未実行、旧版を独立集計。
## 8. 実行・性能
manifest検証→binding/観測coverage確認→anchor抽出→候補event index→前提確認→制約付き照合→追加刺激検出→checkpoint連携。単一domain固定anchorはedge/signal/phaseの索引で線形走査可能。可変windowや並列/部分順序は候補graph・制約solver、候補爆発で停止時partial。時間順のchunk/cursor、境界を跨ぐ未処理windowとtransaction ledgerを原子的に保存。再開時digest・lease照合、重複取込はidempotent、矛盾観測は上書きせず競合。過去結果は保持し変更でstale。正式API/DDL未確定。
## 9. FIFO例
既存examples/sync_fifo/specs/fifo.md REQ-FIFO-003/004/005/007。default 32×8。Full同時要求はpre occupancy=8,rst_n=1、sample wr_en=rd_en=1を要求。期待wa=0,ra=1,post occupancy=7は別checkpoint。readで空きが生じた次edgeにwriteするケースはE1のpre occupancy=7、wr_en=1,rd_en=0を要求し期待wa=1,ra=0,post occupancy=8。E0の誤受付が後続前提に影響するなら明示する。Fullで3回連続write要求を行うケースでは各edgeの要求・Full前提を照合（単発実行や間欠は代替不可）。局所pre観測はresetからの到達証明ではない。data内容未指定でも観測された要求を捏造しない。
## 10. UI
左右に承認済みパタンと実行Sequence/Driver/波形操作を並べ、下段に計画刺激・実入力・実pre状態・実受付/完了・期待と結果の独立lane。差のあるedge、欠落、順序ずれ、repeat不足、追加イベント、曖昧相関をクリックし原文/RTL/Checker/波形へjump。固定階層図と同期し、未観測と0を明確に区別。Operation MatrixとCoverageから同じrun/caseへ遷移。色のみで表示しない。
## 11. 受入
合成二値・固定anchor・同domainの明示セル照合を参照実装で確認する。実波形adapter、UVM、可変window/部分順序solver、CDC、正式DB/GUI、独立goldレビューは未実施。fixtureの値は実DUT測定でない。
