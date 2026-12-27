# v0.99d 仕様横断静的監査・正式化差分の詳細化

実査日: 2026-12-17 JST。基準commit `55ee22e263fea8e4520d675d5a39ea2543de6c2e`、tree `21dcdb64987552056f9cd79e6100be28d7667019`。
[実装準備ゲート](../../docs/implementation-readiness-gate.md)、[要求・受入対応](../traceability/readiness-trace-matrix.md)、[詳細義務候補](../acceptance/readiness-detail-obligations.md)、[共通受付DDL](../proposals/m2-request-registry-ddl-candidate.md)に続く監査。**静的構造PASS / 正式化NOT_READY**。既存正式Schema/API/DDL、段階、受入判定、優先度は変更しない。

## 1. 検査対象・再現性

基準の追跡blob 511件（root 2、docs 203、api 2、schemas 4、db 6、examples 175、tests 117、tools 2）。docs内Markdown197件＋root 2件、schemas/apiのJSON6件：計205件の本文を取得し、すべてGit blob SHAを照合。残るexample配下のMarkdown7件、他のJSON、RTL、SQL、画像、テスト本体などは今回の本文静的検査に含めない。リンク先の存在は基準tree全体から判定する。

|検査|実数|判定|
|---|---:|---|
|Markdownの単純インラインローカルリンク/画像path|362|未解決0|
|外部リンク|1|疎通・参照内容は未検証|
|JSON内部 $ref（6ファイル）|769|未解決0、外部ref0|
|既存API pathの構造維持|13/13|一致、候補全27 path|
|既存API componentの構造維持|全既存定義|差分0|
|正式10 kindと追加候補10 kind|20|名前の重複0|
|候補Schema $defsをOpenAPI Comb_型へ変換|35/35|参照名を置換後に構造一致|
|検査器自身の合成試験|9/9|正常、欠損、旧契約差分、型重複、hash不一致等|

[基準inventory](../../tests/readiness/cross-contract-static-inventory-v099d.json) と [計算結果](../../tests/readiness/cross-contract-static-result-v099d.json) を保存する。[検査器](../../tools/validate_cross_contract_static.py)は標準ライブラリのみ、読取専用。inventoryのpathは固定treeから取得したもので、含まれる全pathの本文が照合済みという意味ではない。

現行checkoutとはREADME等が異なるため、基準commitを別worktreeに置いて再検査する。

```sh
git worktree add --detach ../ael-static-v099d 55ee22e263fea8e4520d675d5a39ea2543de6c2e
python3 tools/validate_cross_contract_static.py --root ../ael-static-v099d --inventory tests/readiness/cross-contract-static-inventory-v099d.json
python3 -m unittest discover -s tests/readiness -p test_cross_contract_static.py -v
```

Linux / Python 3.12.16で、基準の205対象本文を配置して上記と同等の検査を実行。exit 0はこの静的検査の成功のみ、exit 1は検査不一致。inventory条件不正などによる例外も成功ではない。正規表現で単純インラインリンクを検査するため、Markdown AST、reference-style、HTMLリンク、アンカー見出し、外部疎通、コードブロック内の誤検出、JSON Schema validatorによる全制約、OpenAPI仕様妥当性、実際のSQL/製品API/GUIは別途検査する。参照が存在しても意味的に正しい保証はない。

## 2. 正式化の個別判断票

以下は既存指摘に対する判断候補・受入案であり、追加正式要求・承認済み仕様ではない。既存REM 55件、XREV2 18件を閉鎖・複製しない。

|ID / 優先|根拠・差分|判断候補と合格に必要な証拠|
|---|---|---|
|CR99-01 / P0|[24](../verification/24-verification-completeness-algorithm.md)は義務の既知適用集合Aを分母とする。 [v0.98](../verification/m2-evidence-approval-integration-contract.md)はcheckpoint集約で適用性不明を除外しない。|義務単位の既存率、checkpoint単位集約、適用判定の進捗を分離。単一のcoverage%に混ぜない。§3の対照をAPI/CLI/UIそれぞれで照合。XREV2-007〜010|
|CR99-02 / P0|[19](../data-model/19-schema-contract.md)のEvidenceRunは(patternId,checkpointId)一意。現行schemaはartifactId nullも許容するがPASS/FAILは根拠必須。[v0.98](../verification/m2-evidence-approval-integration-contract.md)は別instance/版を区別する。|旧型を破壊せず、実行manifestの一意scope照合と適格性をCoreで検査。null PASS/FAIL、別instance、同一CP別run、hash破損、不明scopeで現行PASS禁止。正式拡張の要否をG5で判断。XREV2-007〜010/011|
|CR99-03 / P0|[v0.92](../combination-analysis/m2-combination-integration-review.md)のCaseAssessmentは表示用記述、[v0.93](../data-model/m2-type-state-storage-contract.md)では採用後の正本候補。|正本候補と派生CaseEvaluationを明確に区別。GETだけで正本/Reviewを作らない。draft→承認の別操作、失効、再索引、旧版、旧loaderによる追加kind拒否を試験。XREV2-013/017|
|CR99-04 / P0|[33](../combination-analysis/33-decision-table-workbench.md) §10.2のcase keyはtable+axis/partition、[同一性候補](../combination-analysis/combination-identity-review-contract.md)はprofileも含む。v0.99bの既知差分を再確認。|旧IDの解釈を維持したまま新codec候補の採否決定。2 profileで同じtable/partition、軸順変換、旧IDの単射対応、衝突、意味変更、移行undoのgold。曖昧な旧IDは自動割当しない。XREV2-006/017|
|CR99-05 / P0|[API候補](../combination-analysis/combination-api-storage-contract.md)、[v0.94](../data-model/m2-request-publication-contract.md)、[v0.96](../workbench/m2-error-diagnostic-ui-contract.md)の書込失敗・403/503・index_pendingの正式契約差分。|HTTP失敗と永続副作用を別状態で表す正式改訂案。既存13 path互換の判断、操作結果照会・未索引状態の契約を決める。応答切断前後、認可失効、旧索引、404隠蔽、同一request再送の実サーバ試験。XREV2-003/004/013|
|CR99-06 / P0|[受付DDL](../proposals/m2-request-registry-ddl-candidate.md)のoperation_id一意性だけでは下流の確定結果と同一txにならない。|下流work DB内に同一operationのdurable effect参照を記録する候補を§4で明確化。DB単体試験の成功と複数DB復旧を区別。XREV2-003〜005/014|
|CR99-07 / P1|[追加ロードマップv0.41](../../docs/extended-specification-roadmap.md)は101〜155の歴史的一覧。現行の機械ロードマップは101〜160、[AI Review Workbench](../ai-harness/ai-review-workbench-contract.md)が156〜160を定義。|古い55件を現行総数として読まない。現行60件の正式採用状態は候補のまま。既存2/3ペイン・関連線と下/右ドックを保持し、手動取込・利用者認証CLIの受入を別段階で実施。XREV2-016/018|

## 3. 適用性・検証完了率の詳細対照案（CR99-01, 02）

義務の評価とcheckpointの結果は多対多。義務1件をcheckpoint件数だけ増やさない。選択snapshot/profile/instanceと評価時刻、集合識別子、根拠集合が揃う範囲のみ同一集計とする。旧版の結果は履歴表示のみ。適用性違いのprofile比較は別集計。

|表示軸|分子/分母または状態|旧契約との関係|
|---|---|---|
|適用判定進捗|(A+N)/(A+U+N)|24を維持。集合不明はunknown|
|計画・実装・評価・現行合格率|P/A, I/A, E/A, S/A|24を維持。義務単位、A=0ならN/A|
|checkpoint集約|既知FAIL優先、すべて適格PASSかつ集合完全でPASS|v0.98の候補。Uを勝手に承認済みNAへ移さない|
|網羅完了可否|適用性未決、集合不明、必須未実行、必要承認不足を独立列挙|単一比率では判定しない。未決ありで全条件完了不可|

対照案:
1. A=20,U=4,N=6,P=16,I=12,E=9,S=7：適用判定26/30=86.7%、計画80%、実装60%、評価45%、合格35%。U=4を表示し全条件完了不可。
2. A=0,U=5,N=0：既知適用率はN/A、適用判定0/5、未決5、全条件完了不可。
3. A=0,U=0,N=5：承認済みNA 5、適用判定5/5、既知適用率N/A。「全PASS」と表示しない。NA承認失効時にはNからUへ戻し再集計。
4. CP-WR PASS、CP-OCC not_run、CP-DATA FAIL：現行適格CP-DATAがFAILならパタンFAIL。既存EvidenceRunのrawStatusを変換しない。CP-DATAが旧版だけなら現行FAILに混入せず未完・鮮度を表示。
5. runが別instanceの完全一致digestを含んでも、instance対応が独立に確認できなければ現行結果へ投影禁止。PASS artifactId=nullはCoreで適格性拒否。UI上はraw記録があれば候補/異常として確認できるが現行合格に加算しない。

率の分母、除外、未確定、集計版は同じreadモデルから返す。画面内で再集計した別分母を作らない。比較時の対象・フィルタは版つき。以上は設計対照であり、採用・実サーバ試験は未実施。

## 4. 共通受付と下流effectの復旧対照案（CR99-06）

- 探索作業DBはproject/operationIdと元request、action/inputDigest、適用結果の参照・更新revisionを永続対応させる候補とする。resultRefが別データなら同じ下流tx内で記録し、registry更新とは分離。正本公開はimmutable generationとhead/intentの照合を用いる。
- registryの状態だけ、HTTP結果だけ、時刻だけ、索引だけで実行済みを推測しない。再実行は「未適用が確定」かつ同一operation・認可・lease・base世代が有効な場合に限定する。
- 結果の特定不能、下流整合異常、認可失効、別head、旧worker結果は自動再適用しない。復旧に必要な範囲だけ診断し、未解決時はrecovery_required。

|停止点|再起動で期待する観測|禁止される挙動|
|---|---|---|
|受付永続化後/下流tx前|未適用が確定して同一operation再開|新規request/operation生成|
|下流tx内、commit前|下流副作用とeffect参照の両方rollback|片方だけを完了と解釈|
|下流tx commit後/registry更新前|同一operationのeffectを再読して結果再構築|操作二重適用|
|registry確定後/応答前|認可再確認後、既存結果を再返却|探索cursor二重加算、承認重複|
|正本head切替後/索引前|公開済み、当該世代の再索引|正本巻戻し・旧索引の現行扱い|
|effect参照破損/曖昧|recovery_required、診断、手動確認|成功または未適用と断定|

次の正式DDL候補は下流側のoperation/result参照と同一tx制約、旧work_requestとの移行、leaseのfencingを設計する。Windows/Linux実ファイルDB、2worker、障害注入で一意副作用を検証するまではG5未達。本書はDDL変更・製品Core実装を行わない。

## 5. 残件・順序

基準treeのtests/contractsは113ファイル（JSON83、MJS24、Python6）、check_で始まるrunner19本。ファイル名・拡張子による分類であり実行可否や試験数ではない。tests/readinessは別。mainの追跡treeに製品ソース・起動manifest・CI workflowを確認できていない。他branchや実行環境は判定外。

1. G0：各runnerの実行コマンド、入力、依存、expected/actual、生ログ、未実行理由を台帳化。残るexample Markdown7件、Markdown AST、機械契約の制約・全受入対応へ範囲拡張。
2. G5準備：CR99-01〜06の正式意思決定、要求・受入・型・保存先対応、候補との差分パッチと互換性・故障試験。利用者の承認・独立レビュー以前に正式契約を書換えない。
3. G1〜4：MVP技術スパイク、独立gold、同期FIFO実RTL/SVA、ブラウザの左右比較・関連線・根拠追跡の実受入。M2正式化はG5、AIの拡張はM4以降の既存範囲を維持する。
4. G6〜7：型・正本・運用ゲートの全必須証拠と承認を揃えてから正式凍結を再評価。

今回増えたのは検査証拠と差分判断候補。旧REM、XREV2、v0.99a/b候補義務のreviewState/verdictは維持。G0/G2部分達成、G1/G3/G4未達、G5〜7blockedを維持し、v1.00正式凍結を宣言しない。
