# v0.97 実装タスク・依存関係統合契約（候補）
11、05、readiness backlog、round2、AGENTS.mdを照合。現行rootはAGENTS.md/README.md/api/db/docs/examples/schemas/tests。root一覧のみで実装の不存在を断定しない。既存DEV20件、REM55件を維持し、新規候補は子作業。M0〜M2をMVPとする。

## 1. DEV/REM/AT対応候補
|DEV|依存DEV|REM対応|主要受入候補|成果物|
|---|---|---|---|---|
|001|なし|001,002|SP01〜12|技術決定記録、起動spike|
|002|なし|003|AT022,023|Shell、theme、2pane|
|003|なし|004,015,021|REQ-FIFO001〜008、TEST-U07〜12|実fixture、独立gold|
|004|002,003|005|AT006,007,019|selection/history|
|005|002,003,004|006|AT001〜003,021|精密span比較|
|006|005|007|AT004,005|Pattern/SVA viewer|
|007|001,003|008|AT017|loader/schema|
|008|001,007|009|AT021|Markdown map|
|009|001,007|010|AT008〜010|SV adapter|
|010|008,009|011,012|AT008〜011,024,027|resolver/index|
|011|007,010|013|AT011,013,017,025|CLI/rules|
|012|010,011|014|AT018,024|snapshot API|
|013|006,012|029|AT001〜007,019|実API比較|
|014|013|028|AT011,012,014,026|matrix|
|015|012,013|027,030|AT012,018,027|draft/review|
|016|007,011|028|AT014〜016,030|evidence|
|019|007,013,014|016,019,020,021,022,025,026|DT/EXP M2|決定表|
|020|019,015|017,018,023,024,027|OPC/GREV M2|動作組合せ|
|017|013,014,015,016,019,020|031|AT001〜027,030、M2追加、P0性能|総合E2E|
|018|017,019,020|031|再現導入|guide|
REM004はfixture利用と読込、REM015は独立oracle作成と実行を分割。REM028/031等の複数DEV対応は共有成果物であり二重完了計上禁止。ATは主担当候補で全件対応確定ではない。AT028=M4、029=M3。33〜36の全ID別適用性はXREV2-001として未閉鎖。

## 2. 依存DAG
11の依存を手動転記しtopological sortを実行、20/20 node、循環0。最早並列wave:
W1 001/002/003
W2 004/007
W3 005/008/009
W4 006/010
W5 011
W6 012/016
W7 013
W8 014/015
W9 019
W10 020
W11 017
W12 018
waveは工数・日程ではない。前wave全完了を待つ必要はなく個別依存成立で開始。契約承認、fixture、CI、レビューの追加gateは別。016はAPI実装と並行可能だが共有型変更は先に合意。

## 3. 追加契約gate
G0 基準commit固定、現行tree/契約runner確認、要求inventory。
G1 DEV001技術決定（Windows/Linux、版、license、span、loopback）。
G2 DEV003 FIFO正本・独立gold、正常/故障対照。
G3 M0 操作可能比較、DEMO明示、実ブラウザ証跡。
G4 M1 loader/adapter/index/CLI/API、実fixture、精密span、異常系。
G5 M2正式契約承認: 10追加kind、Review target、canonical/digest vector、OpenAPI14追加path、DDL/移行、journal、状態軸、M2受入対応。候補を正式loaderに無断混入禁止。
G6 M2実API、matrix、review、evidence、decision/interaction/gap、全適用AT。
G7 P0性能/安全/導入/独立レビュー。MUST未達、偽PASS、誤リンク、破壊書込、外部無断送信はrelease阻止。
G5はDEV019/020の正本書込前必須。G0〜G2の調査・mockは並行可。G5未決でもM0/M1を無条件停止しないが影響契約の実装は止める。

## 4. 作業パッケージ・所有権候補
|package|DEV|主担当候補|変更領域候補|
|---|---|---|---|
|WP-A|001|Core担当|依存manifest、spikes、起動|
|WP-B|002,004,005,006|GUI担当|web/、viewer、state|
|WP-C|003|Oracle担当|examples/、tests/fixtures/|
|WP-D|007〜011|Core担当|core/model/parser/index/cli|
|WP-E|012,016|API担当|core/api/evidence|
|WP-F|013,014|GUI担当|web/api/matrix|
|WP-G|015|Core+GUI分割|review service / drawer|
|WP-H|019,020|契約+Core+GUI分割|combination service / workbench|
|WP-I|017,018|独立QA/導入担当|tests/、benchmarks/、guide|
新規directoryは提案、DEV001で確定。schemas/api/db/docs規範は契約管理者のみ変更PRを統合。generated typesは単一生成元。Codex/Claudeへの固定割当はv0.98で提案し所有者承認。独立QAは実装者の自己承認不可。人承認が必要な規範変更をAIだけで確定しない。

## 5. PR分割と競合
1 PRは1 DEVまたは明示した子作業。共通契約変更→生成型→Core→API→GUI→E2Eの順に依存PR。UI mockと実APIの型は共通。worktree/branchは基準SHAと書込pathを宣言。重複pathは直列化、共有契約の変更通知、rebase後に契約/対象回帰を再実行。並行agentが他agentの未commit差分を消さない。PRを小さくするために異常試験を後回しにしない。巨大PR/無関係リファクタ/未承認schema変更禁止。

## 6. 開発ハーネス
TaskManifest={taskId,devRefs,remRefs,requirementRefs,acceptanceRefs,baseCommit,readSet:[path,blobSha,sections],writeSet,dependencies,gateRefs,owner,reviewer,commands,expectedArtifacts,exclusions}。
TaskEvidence={taskId,commit,changedPaths,requirements:[id,status,evidenceRefs],tests:[id,command,exitCode,verdict,rawRef],unresolved,reviewRef}。
論理型候補。開始時に必読AGENTS/01/05/11と対象契約、機械schema/API/DDL、関連fixtureをreadSetへ。単なる既読チェックではなく要求→実装箇所→試験の対応を出す。未読/版変更/矛盾はblocked。readSetのSHA変化で影響レビュー。writeSet逸脱は説明と再承認。要求の未割当、AT未対応、依存循環、候補規範の誤昇格、テストskipを機械検査候補とする。全文意味理解の保証ではない。

## 7. タスク状態
proposed→ready→in_progress→review_pending→accepted。blocked/rework/canceledを別状態。readyは依存・契約・担当・試験条件成立。acceptedはcommit、実行証跡、適用MUST、独立レビュー成立。コード作成済みとacceptedを分離。未実行/unsupported/timeoutをPASSにしない。依存契約変更時はneeds_revalidationフラグ。完了率は適用タスク数と状態を明示し工数と混同しない。

## 8. M3〜M5
REM032〜040: IR/elaboration→typed evaluator→solver→高次探索、async FIFO/AXI独立fixture、EDA証跡、半導体固有契約。REM041〜048: AI inventory/queue/反証/adapter/holdout、Diagram/Timing/MCP。REM049〜055: L2/NoC→SoC、性能/電力等、文書/EDA、stress、運用。依存詳細は各段階前に再確定。MVP必須化禁止。

## 9. 横断指摘の扱い
XREV2-001/003/006/007/016/017等はopenのまま。v0.90〜96は解決候補で閉鎖証拠ではない。G0で全inventory、G5で正式機械契約・AT対応、G7で実行証拠。XREV2-002は現行treeとspike結果で確認。旧XREV-008/010/014/015も維持。既存AGENTSは今回変更しない。

## 10. 受入候補
TASK-U01〜20（未実行）: 01全DEV存在、02依存循環、03 REM未割当、04 AT未割当、05 M3混入拒否、06 gate未達、07 readSet欠落、08 blob変更、09 writeSet逸脱、10 shared契約競合、11 mock/実型一致、12 fixture独立、13 PR証跡、14 skip、15 未実行、16 stale依存、17 rebase回帰、18 独立承認、19 release阻止、20 再現導入。
DAGの転記検査のみ実施済み、製品試験ではない。全REM/ATの逐条対応、機械manifest/validator、GitHub issue/PR作成、担当承認、実装は未実施。次回v0.98 Codex/Claude実装指示。
