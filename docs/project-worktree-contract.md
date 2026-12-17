# Project Worktree 管理契約 v0.82（EXT-149候補）

## 1. 目的
v0.74の実行台帳、v0.75の意味競合、v0.47の変更ゲートを物理作業環境へ接続する。M3のローカルCore管理機能、M4のAI adapter連携。M0–M2、schema v1、API、DDLは変更しない。Git worktreeは作業ディレクトリ分離でありセキュリティsandboxではない。管理外のGit操作を強制制御できるとは主張しない。

## 2. 管理単位
WorkspaceRecord {id, projectId, repositoryIdentity, taskRef, attemptId, lane, baseCommit, branchRef, canonicalRoot, gitCommonDir, gitDir, leaseEpoch, generation, scopeDigest, environmentDigest, state, journalRef}。
RepositoryIdentityは正規化したcommon dirと登録IDで識別しremote URLだけで同一視しない。branch名はCore発行の一意IDを使用しユーザー入力をコマンドに連結しない。Workspaceの実体と台帳を別に照合する。
状態: requested → provisioning → ready → active → frozen → submitted → retained → cleanup_eligible → removed。blocked/quarantined/recovery_requiredは別状態。提出は承認・統合完了ではない。

## 3. 作成
登録repoの正本HEAD、object format、対象commitの存在、権限、予約、空き容量、Git能力を確認。baseは完全commit IDで固定。元checkoutがdirtyでもその変更を自動取込・stash・resetしない。必要なら明示snapshotを別候補として作る。
Coreは専用管理root配下に新規ディレクトリを予約し、git worktree add -b <uniqueBranch> <path> <baseCommit> をargv配列で実行する。既存path/branchを再利用しない。作成後worktree list --porcelain、HEAD、branch、git dir、common dirを照合しjournalへ記録。途中失敗時は不明な実体を削除せず隔離。Git hooks、filters、submodule、LFS、外部diff等の副作用を能力検査し、許可なしのネットワークアクセス・コード実行を防ぐ。安全なcheckoutが保証できなければ停止。

## 4. 分離と権限
タスク別にsource、build、temp、logs、waves、home/configの書込先を割当。OS sandbox又は独立アカウント等の実効境界がない場合はadvisoryと表示。共有Git object/ref/config、hooks、credential、外部パスへの書込は通常workerに許可しない。厳格な隔離が必要なblind laneは別clone/隔離実行環境を選ぶ。worktreeのみでは他laneのobject閲覧を防げない。
canonical path検査は文字列prefixではなくcomponent境界と実体を使用。symlink、junction、reparse point、hardlink、case alias、UNC、drive相対、予約名、末尾空白、path traversalを考慮。検査後の差替え競合にはOS境界が必要。外部送信既定禁止。秘密・巨大ログ・索引・個人設定はcommit対象外。

## 5. EDA実行
RunEnvironment {tool/version, executableIdentity, OS, architecture, compileOptionsDigest, filelistDigest, macroDigest, includeDigest, libraryDigest, profile, seed, licensePolicy, outputRoot}。
VCS/Xcelium等のcompile、elaboration、simulation出力はworkspace/run別に分離。相対includeとfilelistの基準dirを固定。共有cacheは入力digest一致かつimmutableで検証済みのものだけ読取。ライセンスslot予約とCPU/RAM/disk上限を別管理。波形・coverage DBはartifact storeにdigest付きで保持しGitへ自動追加しない。別profile/seed/tool versionのPASSを流用しない。Windows/WSL/Linux間で同一checkoutを同時編集する運用は既定禁止。OS固有のpath/改行/実行bit差を検査し未対応はblocked。

## 6. 実差分と提出
base→candidate commit差分、index、unstaged、untracked、ignored生成物、rename/delete、submodule pointerを区別。Git statusだけで許可範囲を判定しない。実変更pathとv0.75の意味impact closureを再計算。許可外変更は隔離しscope拡張を申請。候補commitにはtask/base/snapshot/actualDiffDigest/環境/試験証跡を紐付ける。commit対象を明示し git add -A の無条件実行を禁止。未追跡の必要成果物が残る場合は提出未完了。workerはmainへ直接push、force push、他branch削除を行わない。

## 7. 統合
Coreが統合専用workspaceを現行headから作成。候補を適用し、テキスト競合と意味競合を別検査。FIFO Full時同時read/writeのRTLとSVA変更、AXI AW/W owner条件、NoC credit更新などは別pathでも競合候補。統合tree digestに対して必須検査と独立レビューを実行。正本ref更新は期待head、権限、lease、承認digestを照合したCAS。head変化時は再統合・再検査。旧branch単体PASSを統合PASSにしない。

## 8. 中断・復旧
作成、freeze、提出、統合、削除の各intentと結果をjournalへ永続化。DBとGit/FSは単一transactionではないため起動時に実体を再照合。lease失効後の旧worker結果は現行採用不可。旧processの停止確認ができなければ同じworkspaceを新workerへ割当せず新規作成。dirty差分・untracked必要成果物は保護し、秘密を含む可能性があるため自動外部退避しない。cancelは新規dispatchを止めるが成果物削除を意味しない。未知workspaceはquarantineし自動採用しない。

## 9. 削除
cleanup条件: 管理対象のidentity一致、現行leaseなし、process停止確認、未保存変更なし、必要artifactのdurable保存とdigest検証、保持期限・承認成立、統合又は却下記録あり。条件不明ならretain。git worktree removeの通常操作のみを既定とし、force、reset --hard、clean -fdx、pruneによる自動破棄を禁止。branch削除は別承認と参照確認。削除途中のcrashはjournalと実体を照合。容量不足時もdirty成果物を自動消去しない。

## 10. Workbench
タスク/AI別のbranch、base、実体path、lease、dirty状態、差分、影響要求、EDA実行、容量、競合、隔離能力を表示。仕様・RTL・検証パタンの左右比較は候補snapshotへ切替可能とし、正本と候補を明示。freeze、提出、再作成、復旧、削除は権限付き操作。管理外操作・不明状態を緑の正常表示にしない。

## 11. 受入・性能
WT-X01 clean base作成、X02 dirty元checkout保護、X03 branch/path衝突、X04 symlink/junction逸脱、X05 shared Git権限、X06 blind lane隔離、X07 EDA出力分離、X08 cache版違い、X09 旧lease拒否、X10 process停止不明、X11 未追跡成果物保護、X12 意味競合、X13 head変更、X14 作成途中crash、X15 削除途中crash、X16 Windows/WSL差異、X17 容量不足、X18 未承認外部送信、X19 管理外workspace、X20 GUI snapshot切替。
作成時間、並行workspace数、追加disk使用量、cache hit、復旧時間、失われた変更数、誤採用数を測定。性能目標は実機測定後に確定。今回の文書は候補契約であり、実Git/OS sandbox/EDA/DB/GUIの試験・実装は未実施。
