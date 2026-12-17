# 複数AI並行作業・競合制御契約 v0.75（EXT-141候補）
## 1. 目的・適用範囲
18/85/86/97/98、v0.47/73/74を補完。Codex/Claude等が同じ半導体プロジェクトで独立タスクを継続する際、ファイルの上書きだけでなく仕様・RTL・検証義務間の意味競合を防止する。M3決定論的衝突検出、M4外部AI orchestration。MVP/schema v1不変。EXT-149の物理worktree管理は別契約。AEL管理外の直接編集・外部エージェントまで強制制御できるとは主張しない。
## 2. 型と作業分離
ParallelTask {id,runPlanRef,workItemRef,role,lane,baseCommit,snapshotId,profileRefs,contractDigest,scopeRevision,readSet,writeSet,impactSet,closureStatus,dependencies,workspaceRef,leaseRef,authorizationRef}。ResourceKey=(projectId,kind,stableId,configurationScope) とし kind=artifact/path/requirement/decision/operation/symbol/parameter/interface/domain/checkpoint/obligation/checker/evidence/policy/index 等。構成条件の重なりは型付き条件評価、判定不能はunknown。共有原文のread/readは許可する。blind laneは同じ原文を読むことを競合とせず、相互出力はアクセス制御で隔離（v0.73）。作業用候補と正本のnamespaceを分離。候補作成者が正本承認者を兼ねない。
## 3. 事前scopeと実差分
Coreが版固定された参照索引・型・requirement linksから入力readSet、許可writeSet、影響impactSetを導出。impactSetは変更で再検査すべき依存資源（書換許可ではない）。依存閉包は仕様からRTL/SVA/scoreboard/coverage/資料、逆方向のアンカー・interface利用者、parameter/config、clock/reset domain、macro/include、生成元、共有検査policyを含む。全辺の種類/方向/探索打切り理由・index版・未解決参照を保持。宣言scopeは見積りであり実際の編集/読取を保証しない。提出時はGit等の信頼境界内で実diffを取得しrename/delete、未知ファイル、生成物、型・シンボルの変更、checkout外パスを検査。増えたscopeは新revisionで再申請。既存予約と衝突する場合は待機し無断拡張不可。解析できない部分はunknown。原文と対応位置は非破壊。
## 4. 判定規則
PairConflict {taskRefs,baseRefs,scopeDigests,classification,resourceRefs,witnessRefs,dependencyPaths,action,limitations}。判定は保護違反・版不一致・閉包不明の順に処理し、次いで競合分類を複数保持する。W_A∩W_B（同一書込資源）=write_write、W_A∩R_Bまたは逆=read_write、I_A∩(W_B∪R_B∪I_B)または逆=semantic_overlap（I=impactSet）。具体ファイルへの同時変更は別workspace内の候補生成まで許容可能だが統合は直列化。renameの旧/新path、親子資源、alias、同一moduleの共有parameter、構成の重なりを正規化する。異なる構成であっても共有ファイル・共通定義の書込は分離しない。衝突なしは既知閉包内だけの disjoint_candidate、全仕様の独立性証明ではない。read/writeは凍結snapshot上での独立調査は許容、採用前の再照合を要求。Git自動merge成功≠意味整合。論理条件の排他を認めるには同じscopeの承認済み設計前提下での証拠が必要、未知は分離不可。相互依存する3件以上も統合候補全体で閉包を再評価し、pairwise判定の合計だけで安全扱いしない。
## 5. 予約とscheduler
Reservation {id,taskRef,scopeDigest,keys[],mode,epoch,owner,expiresAt,revision,generation}。共有readまたは排他的write/merge予約候補。Core DB transactionで全必要予約を一括CAS、部分取得のまま待たない。安定順序はproject/key、優先順はv0.74 priority/aging/ID。未取得時はblockerと影響経路を記録、別のready taskを選択。lease expiration後は新epoch、旧ownerの採用・延長不可。予約解放は同一owner/epochのみ。予約喪失・原文変更で結果は候補として保存し現行採用を拒否。全体lockの長時間保持を避け、解析はsnapshot読取、統合時のみ短い排他を使う。DB分断は採用停止。予約待ち循環診断、飢餓監視、priority手動変更の監査を行う。ユーザー取消済みのtaskを再起動しない。外部Git・AI processの排他保証ではない。
## 6. 統合手順
MergeCandidate {id,parentCommits,taskRefs,baseCommit,candidateTreeDigest,actualDiffRef,closureDigest,conflictRefs,gatePlanRef,reviewRefs,state}。1) 正本headを凍結し候補のbase/lease/権限/commit内容を検証。2) 実差分を統合sandboxへ適用（正本非変更）。3) テキスト競合・意味競合を列挙。4) 解決案をdraft化し未解決のまま反映しない。5) 統合tree全体にv0.47 GatePlanを発行。6) 変更で無効化される仕様/リンク/独立oracle/検証/waiverを再評価。7) 必須試験と独立レビューを統合digestに固定。8) 権限・head・policy・lease・reviewのCASにより反映。head変更時は新candidateを作り再base/検査。旧branch単体PASS、旧digest承認を統合PASSへ流用しない。別外部Git更新との原子性は保護refとjournalで設計し、反映結果不明ならhead/commit照合して採用処理の重複を防ぐ。rollbackは履歴を残す新変更としてレビュー、他者変更を消す強制pushは禁止。
## 7. 人の裁定とAIの役割
競合は conflict_open→resolution_proposed→checking→needs_review→eligible→applied。blocked/stale/canceledを独立。解消方法は scope_split / serialize / rebase / combine / choose_after_review / defer。AI多数決・モデルの強さ・最終書込者で採用しない。設計者が仕様正本、適用構成、根拠、再検証義務を確認。却下案・旧期待・反例は消去せず履歴へ。純粋な独立候補収集は正本変更に該当しないが候補IDごとに保持。CIや正本変更の制約がadvisoryしかない外部環境は警告。
## 8. 半導体事例
同期FIFO: AがFull時同時read/writeの受付RTLを変更、BがSVAのwrite拒否期待を変更。別pathでもREQ-FIFO-003/007と義務の影響閉包が重複。Aがbypassを導入しBが旧期待のままでも統合treeで原文根拠と独立oracleを再評価、Bの期待変更だけでPASSにしない。AXI Write Arbiter: AがAW受付、BがW owner release条件を変更するとFIFO先頭owner/last beat条件を共有。L2 MSHR: 一方がrefill先のwaiter mask、他方がmerge受付を変更すると同edgeの完了集合に影響。NoC credit: 送信許可とcredit受信更新の変更は同じcredit不変条件で検査。独立IPのローカル注釈修正で共有interface/policyに波及しない閉包であれば別task継続。これらは設計例で実際のエージェント作業結果ではない。
## 9. GUI
Workspace一覧にtask/owner/branch/base/snapshot/lease/予約/実差分/影響IP/状態。競合パネルは左右の差分、中央に同一要求・依存経路、原文・RTL・検証パタンへジャンプ。衝突理由をファイル重複・意味依存・版・権限・unknownに区別。解除/予約拡張・直列化・再試行・裁定は権限付き操作、履歴を保存。独立作業が継続していることと統合完了を別表示。
## 10. 性能・評価
逆引き索引 ResourceKey→active task/impact closure、版固定bitsetまたは疎集合で候補対を絞る。全taskのN²比較を常時行わず、変更scopeに隣接する候補対を再評価。巨大共有資源・未知閉包は上限で打切ってunknown、競合なしへ格下げしない。予約待ち時間、衝突検知精度・漏れ、誤停止率、独立task継続率、統合後回帰、旧lease拒否率、失われた変更件数を計測。実測前の性能保証なし。100 task等の評価規模は候補目標、実機検証で決定。
## 11. 受入・境界
合成固定vectorでscope判定・遅延結果拒否・統合ゲートの限定参照処理を試験。実Git worktree、分散DB予約、OSファイルlock、実AI、AST依存閉包、条件排他証明、独立レビュー・GUI・統合RTL実行は未実施。正式schema/API/DDLはレビュー後。既存MVP完了条件を変更しない。
