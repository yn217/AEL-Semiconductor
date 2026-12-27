# 最小反例・不具合再現シーケンス縮約契約 v0.68（EXT-131候補）
## 1. 範囲
v0.33/46/50/63/64/65/66/67を補完。既存の失敗traceから調査・回帰に適した再現候補を生成する。M3決定論的縮約と外部runner、M4 AI候補。既存MVP/schema v1不変。検証計画のパタン削減とは別。正本や原本の失敗証跡を上書きしない。
## 2. 入力
ReductionTask {id,revision,snapshotId,profileId,originalRunRef,originalTraceRef,manifestDigest,targetFailureRef,initializationRef,environmentRefs,dependencyRefs,editableScopes,transformationRefs,costPolicy,replayPolicy,limits,engineVersion}。FailureSignature {obligationRef,checkpointRef,checkerRef,instanceRef,observableRef,violationKind,phase,correlationPredicate,comparisonPolicy,sourceRefs}。同一のFAILメッセージだけでは同一failureとしない。固定絶対edgeと対応するtransaction相対edgeは別policy。正当な同一違反判定に必要な項目の一致を要求。根本原因の同一性は別レビュー。複数失敗を保存するタスクは全対象の署名集合を固定。Checker誤報・仕様不足・RTL違反等の種別を混同しない。
## 3. 再現ゲート
原traceは実観測と入力driving情報を分離。seed、tool/RTL/TB/config、clock/reset、external response、初期化、乱数展開値、終了条件、観測bindingを固定。再生で環境合法性、意図刺激（v0.67）、目標署名、必須観測、終端、Checker正当性を照合。結果=reproduced/not_reproduced/different_failure/invalid/unknown/timeout/error/flaky。compile失敗や観測欠落、別checkpoint FAILでreproducedにしない。設計が拒否すべき要求を許可されたnegative testから除去しない。初期状態不明・再生不一致の場合は縮約を保留する。実RTL、仕様モデル、formal witness、合成モデルを区別。
## 4. 変換種類
(1) 無関係transaction群、parent-childの閉包単位、burst全体などを削除候補化。(2) prefix/suffix、idle/stall周期、repeat、clock停止区間の縮約。(3) 長さ、ID、address/data、mask、構成可能パラメータの簡約。(4) 並行動作数、資源関係を縮約。ただしprofile変更は別タスクで、別製品構成のfailureを同一scopeとしない。edge削除（時間圧縮）と同じ時点のidle置換は別。時刻の詰め直し、valid保持、burst LEN/LAST、credit、reset、transaction依存をそれぞれ再検証。観測信号を削除して目標判定を弱めない。波形の表示範囲切出しは実刺激縮約ではない。
## 5. 依存関係と初期状態
依存graphはdriver/sequence、resource allocation/free、accepted transaction、response、ordering、clock域、reset epoch、data generation参照を含む。削除時は閉包単位または承認済み修復規則で整合。依存graphは再現の証明ではなく候補生成。実際のpre状態、accept、ID、epochは新replayから再計算する。fullなどを強制seedしてresetからの到達prefixを削除しない。checkpoint復元は同一実行状態の保存・復元を検証し別初期化scopeに記録。clock edgeやsample/postを混同せず、異domainの局所cycle圧縮を自動適用しない。
## 6. 探索
原traceの再現確認後、費用低下する候補のみ選択。粗いtransaction/chunk削除→細分化→単一変換→値簡約→再度単一変換を検査。ddmin型では現在の列を安定順にn分割し補集合を試行、再現したら採用し粒度を戻す。成功しない場合に粒度を細かくし、最終的に全許容近傍を再検査。unknown/timeoutは非再現としない。複数変換の組合せにより再現性が非単調となるので、削除失敗した枝全体の枝刈りをしない。候補採用ごとに元traceとのevent mapping、変更差分、試行条件、結果を記録。元のfailureが後ろへずれること自体は署名policyで評価する。
## 7. 費用・最小性
CostPolicyは例として (transaction数, driven edge数, 非idle刺激数, payload複雑度) のlexicographic順を事前固定。単位と順序を明示、payloadは承認済み有限候補のみ。best_found=現在の短い再現済み候補、local_minimal=事前定義した単一変換近傍すべてを実行して改善再現なし（unknown/未実行がないこと）、global_minimum_scoped=宣言された有限探索宇宙のより低費用候補すべてが非再現または検証済み無効、又は独立検証済み最適性証明あり。探索宇宙にない別刺激や未対応変換を含む最小性は言わない。1-minimalは全単一削除近傍の意味に限る。最短edgeはv0.65の同一目標・仮定・全短いbound UNSAT等を要求。比較対象の変更後は旧証明無効。
## 8. 実行管理
Candidate {id,parentRef,traceDigest,transformation,originalEventMapping,cost,scopeDigest,validationRefs,replayRefs,outcome}。同一digestと評価設定のみcache再利用、非決定的replayを一回で確定しない。複数回再現方針（seed/実行回数/判定閾値）を固定し、複数結果の揺らぎはflakyとして隔離。時間/試行数/メモリ上限で停止したらbest_found/partial。基準再現確認と最終独立replayを別計測。frontier、試行、最良候補、cursor、leaseを原子的に保存。失敗した試行も保存。変更の並行採用はCAS。別targetをblockしない。
## 9. FIFO具体例
examples/sync_fifo/specs/fifo.md REQ-FIFO-003/004/005/007。default DEPTH=8。仮想mutantはFullでread/write同時要求時にwrite受付を誤って許容。reset後emptyから8回write→Full同時要求が目標受付違反（9 edge、初期reset edge除外）。余分なidleや途中read/write対を削除しても8回の必要な充填は残す。Fullを強制seedする1 edge局所例は別初期化scopeであり9 edge再現の代替でない。readだけやFull writeのみで別違反があれば署名比較で区別。実RTLでなく合成occupancyモデルによる例。data、pointer、memory、応答の検証は含まない。
## 10. UI
原波形/縮約波形を並べ、対応edgeと削除・置換範囲、保持された初期化、費用、再現試行履歴、最初の違反位置、期待/実測、署名、最小性範囲を表示。異なる時間軸は対応markerで比較し無理に同じcycleへ重ねない。仕様、RTL、Checker、Transaction ledgerへ移動可能。回帰パタン化は候補登録し原文・義務・確認済み刺激にリンク、人承認を通す。原traceはいつでも取得可能。正式API/DDL/GUI未確定。
## 11. 受入
合成FIFOと非単調な有限述語に対する単一削除縮約、局所/有限部分列最適性の区別、unknown/予算/別failureの判定を参照実装で確認。独立人承認、実RTL/UVM/SVA、SMT、非決定的外部実行、実DB/GUIは未実施。
