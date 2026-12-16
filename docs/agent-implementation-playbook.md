# v0.98 Codex・Claude実装指示書（候補）
AGENTS.md、v0.97、v0.95を再確認。既存規範を上書きしない。以下は担当割当・ハーネス実装の提案であり、agent起動・権限設定・実装完了を意味しない。

## 1. 共通Goal（両agentに渡す）
AEL--SemiconductorのM0〜M2を実データで動作するブラウザWorkbenchとして実装する。最優先は仕様原文とRTL、検証パタン、SVAの双方向精密ハイライト、複数対応、独立スクロール、選択維持。次に実解析、索引、CLI、snapshot API、検証マトリクス、レビュー、証跡、真理値表、動作組合せを成立させる。ダッシュボードや静止画だけで完了としない。既存DEV依存とG0〜G7を守る。M3以降のsolver/AI自動生成/外部EDA等を無断追加しない。
作業開始前にgit status、基準SHA、担当DEV、依存、必読仕様、機械契約、fixture、受入を確認しTaskManifestを作る。仕様矛盾は根拠節と影響範囲を記録し該当作業をblockedにする。無関係で安全な作業は継続する。正本・gold・期待値を実装に合わせて変更しない。承認されていない候補を正式契約として扱わない。
小さいPR単位で実装、正常/異常/負対照試験、実ブラウザ操作、実行証跡を提出。失敗を隠すskip、固定ID専用分岐、fake API、fake PASS、スクリーンショットの貼付は禁止。未実行をPASSにしない。依存変更後は再検証。完了は独立レビューと必要な人承認を経てacceptedとする。

## 2. Codex向けGoal
主担当候補はWP-A/D/E（DEV001,007〜012,016）、WP-G/HのCore側。まずDEV001でWindows/Linuxの実行環境、SV parserの位置情報、Markdown source map、SQLite FTS5、API同一origin、依存版/ライセンスを比較する。採否の根拠と再現コマンドを保存し、未検証環境は明記する。
DEV003の独立goldを受領後、schema loader→Markdown/SV adapter→resolver/index→CLI→snapshot APIの順に実装。UTF-8 byte/UTF-16/CRLF、macro span、複数span、曖昧/欠落、変更によるstaleを扱う。RTLは正規表現のみで解析しない。APIのsnapshot/profile固定、cursor、CAS、requestId、異常応答、旧snapshot保護を守る。GUIに判定ロジックを移さない。証跡のDEMO/未実行/FAIL/stale/unknownを独立管理する。
M2の正本書込はG5承認後のみ。DecisionTable、Operation、Gap、有限列挙、永続work状態、journal復旧を実装し、未展開を合格にしない。候補schema/API/DDLの正式化は契約変更PRとして分離する。
Claude担当GUIのレビュー時はAPI互換、状態競合、正確なspan、旧応答、性能、安全性を独立再現する。GUI修正は直接横取りせず指摘と再現を返す。

## 3. Claude向けGoal
主担当候補はWP-B/F（DEV002,004〜006,013,014）、WP-G/HのGUI側。最初に実fixtureを用いた操作可能な2pane Workbenchを作る。モダンで低彩度、本文領域を広く、光る装飾を避ける。仕様原文・RTL・パタン・SVAの正確な範囲を選択し、関連roleと複数箇所を移動できること。Follow、pin、履歴、独立scroll、tab、resize、ライト/ダーク、keyboardを実装する。M0の仮応答はDEMOと明示し、実APIと共通型を使う。
DEV013でmockを外し、snapshot/profile/selectionToken/contextEpochを固定して遅延応答を破棄する。APIから受け取った状態を表示し、独自PASS集計をしない。真理値表は条件・期待・適用性・到達性・証跡・鮮度を別表示。動作組合せはdomain/edge/pre/sample/post、同時/順序/重複/介入を区別。未生成行、未探索領域、根拠なし、競合を隠さない。
実ブラウザで1280/1920/2560、125/150%、両theme、連続選択、旧応答、エラー、長文、仮想化を確認。画像だけでなく操作trace、DOM/選択ID、正確なspan、性能raw sampleを提出。既存P0 1500/150/500msを評価し追加stretchと分離。
Codex担当Coreのレビューでは独立fixtureでCLI/APIを再実行し、条件反転、参照切れ、旧版証跡、競合、誤った分母を確認。自分が作ったGUIを自己承認しない。

## 4. 独立OracleとQA
WP-C DEV003は別担当候補（人または別agent）、WP-I DEV017/018は実装担当から独立したレビュー役。二agentしか使えない場合は交差レビュー＋人承認とし、完全独立とは称さない。gold作者と被評価実装者を分離、holdoutは評価時非公開。同期FIFOのfull同時readのみ、empty同時writeのみ、reset、wrap、観測点を原文から独立導出。gold変更は別PRまたは明示差分・独立承認。レビュー担当は正常対照と故障対照を再実行し、実装者のログだけを信用しない。

## 5. 起動順と作業権限
W1 DEV001/002/003を独立開始候補とする。G0で現行treeと未決契約を確認。以後v0.97のDAGでreadyを選択。各agentは担当branch/worktreeのみ編集し、base SHA、writeSet、共有契約依存を宣言。main直接push、force push、他者変更のreset、秘密登録、無断外部送信、承認の偽装は禁止する運用案。共有schema/API/DDL/AGENTS/lockfileは契約担当の直列PR。mergeは人または明示委任された管理者。GitHub権限がない場合はlocal diffと再現手順を提出し登録済みと称さない。

## 6. 必読仕様の選択
全task: AGENTS、README、01/05/11、v0.97、対象受入と機械契約。
Core: 02/19/20/22/27/28、schemas/api/db、v0.90〜92/94/95。
GUI: 03/07/21/27/29/30/32、v0.93/96、workbench-scenarios。
組合せ: 33〜36、combination-record/API/storage/identity/digest契約、operation-combination-cases、G5承認記録。
QA: 05/22、v0.95/96、全対象受入、gold、raw evidence。
章番号は実pathへ解決してblob SHAを固定。関連節の参照先を依存閉包として追加。候補/規範/未決を分類。全文既読の自己申告を合格条件にしない。

## 7. 自律実行ループ
Discover→Plan→Claim→Read→Implement→Test→Inspect→Review→Rework→Publish→Handoff。
ClaimはtaskId/owner/baseCommit/lease/attemptを記録し重複担当を防止する候補。実装前に失敗を再現できる試験を用意し、正常対照も実行。修正後は対象試験と影響回帰。失敗分類は product/contract/fixture/environment/unknown。根拠なしの同じ修正を反復しない。同一原因で3回連続失敗は調査・方針再評価の候補閾値（自動PASSや永久停止ではない）。予算/時間/権限不足はpartial/blocked、次の安全なready taskへ移る。全適用MUSTの証跡が揃うまで完了宣言しない。

## 8. 機械ハーネス候補
開発用 tools/dev_harness/、dev/tasks/、dev/evidence/ を提案。製品Coreと分離。CLI候補: inventory, validate-plan, claim, check-readset, check-diff, run-tests, verify-evidence, review, gate, handoff。
入力はv0.97 TaskManifest/TaskEvidenceと追加TaskClaim、ReviewFinding、Handoff。検査: ID存在、依存DAG、規範性、blob SHA、writeSet（rename両端含む）、未割当要求/AT、結果と実行commit一致、raw digest、未実行/skip、独立review、未決gate。exit 0=対象検査成功、1=阻止条件、2=入力/内部異常、130=中断候補。0は製品PASSではない。CIで再実行し自己申告だけで通過させない。path traversal/symlink、shell injection、秘密ログを防止。意味的仕様漏れは機械検査だけで保証不可。

## 9. PR・Issue・レビュー形式
Issue: DEV/REM、目的、依存、必読、対象外、成果物、受入、writeSet、blocker。PR: base/head、対象ID、変更概要、実装箇所、コマンド/exit/ログ、未実行、UI操作証跡、性能、未解決、レビュー依頼。ReviewFinding={id,severity,requirementRef,path,line,expected,actual,reproduction,evidenceRef,disposition}。P0=偽PASS/誤リンク/破壊/漏洩/MUST重大違反、P1=その他必須機能不良、P2=改善候補（暫定分類）。P0/P1の適用MUST未解決でaccepted不可。修正後に同じ再現と回帰。Issue閉鎖はaccepted証跡と対応し、PR作成だけで閉じない。

## 10. コンテキスト引継ぎ
Handoff={taskId,baseCommit,headCommit,branch,worktree,manifestRef,completedRefs,remainingRefs,changedPaths,lastCommands,testResults,blockers,decisions,nextAction,reviewState}。中断前に保存し秘密を含めない。再開時はgit status/diff、SHA、未commit、依存、readSetを再確認。古い会話の完了申告を証拠としない。新agentは既存作業を削除せず再現する。状態をGitHubへ保存する場合は権限・公開範囲を確認。

## 11. 停止条件
正常停止: 担当scopeの全適用受入・独立レビュー・必要承認・証跡登録。blocked: 規範矛盾、未承認契約、権限、依存未成立、再現不能環境、予算枯渇。安全停止: 破壊的書込、秘密漏洩、誤publishの危険。停止時は未完了一覧と次の再現可能な作業を提出。AI生成件数、経過時間、コンテキスト残量、見た目だけで完了としない。

## 12. 受入候補
AGENT-U01〜24（未実行）: 01基準SHA、02必読欠落、03blob変更、04依存未達、05重複claim、06writeSet逸脱、07rename、08共有契約競合、09候補誤昇格、10MVP逸脱、11mock偽装、12gold改変、13未実行PASS、14skip、15raw digest、16旧commit証跡、17自己承認、18P0未解決、19再開、20権限不足、21秘密、22予算、23実ブラウザ、24gate。
今回は指示書のみ登録。AGENTS.md、既存契約、Issue/PR、CI、機械schema/runnerは変更なし。担当・権限・閾値は未承認。次回v0.99実装準備判定は現行証拠を再取得し、未達ならnot_readyまたは条件付き部分着手とする。
