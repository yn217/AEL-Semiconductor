# 検証義務の抽出・網羅性台帳・独立レビュー詳細 v0.31（候補）
## 1. 範囲
09/24/35/80/81/83を接続する。M2は手動登録済み分母と有限組合せ、M3は決定論的条件探索、M4はAI候補生成。既存正式schemaを変更しない。網羅性は固定した対象範囲に対する説明可能な評価であり、未知要求の不存在証明ではない。
## 2. 原文棚卸し
SourceInventoryはsnapshotId,profileId,artifactRefs,parserVersion,inventoryDigest,units,unavailableArtifactsを持つ候補。SourceUnitはartifactRef,anchorRef,kind,parentUnitId,ordinal,contentDigest,classification,reason。kind=paragraph,list_item,table_cell,table_header,figure,caption,footnote,formula,code_block。表は行列ヘッダと結合セル範囲を保持し、図は図本体と図注を別単位。空セルも明示的にemptyとし未解析と区別。抽出不能なページ/図はplaceholderと理由を登録、原文の代用テキストを捏造しない。
単位は一つの版内で一意。親見出しは文脈参照とし子本文を二重計上しない。複数箇所にまたがる要求は全anchorを関連付ける。原文の意味分類は normative,informative,definition,assumption,reference,unclassified。informativeも承認前に処理対象から除かない。参照先未取得ならblocked。原文の改版はv0.30の意味・位置変更を分離して再棚卸し。
## 3. 要求分解と処理台帳
SourceUnitごとに SourceDisposition {unitId,requirementRefs,classification,reason,reviewRef} を作る。規範単位は最低1要求への対応、または不足候補を必要とする。複合文は条件、主体、動作、対象、期待、時間、例外、適用構成を分離し、AND/OR/優先関係を保持。原文にない受入条件はTBD候補。否定・禁止・保持を肯定動作へ置換しない。
例: Full時にReadがなければWrite拒否、pointerとoccupancy保持、という文から受理拒否・pointer保持・occupancy保持を独立checkpoint候補にする。要求IDは既存19規約。親要求とleafを二重分母にしない。SourceDispositionの承認は要求の正しさの承認とは別。
## 4. 観点適用マトリクス
09の観点IDを正本とし、CDC/RDCを別IDへ分離（19準拠）。合計17 ID: FUNC,BND,CONC,RES,BP,SEQ,FSM,RST,ARB,ERR,CFG,CDC,RDC,CLK,PWR,PERF,END。旧81の「16観点」は16行の表示分類を指すものとして本候補で明示的に修正する。各leaf acceptance×profile×viewpointに assessment を登録。未登録はnot_assessed。applicable/NA/undecidedを区別、NAは理由・有効Review必須。適用判定とpartition展開を別処理とする。
|観点|抽出する問い|
|---|---|
|FUNC|受理、出力、状態更新、非受理時保持|
|BND|0/1/MAX-1/MAX、直前直後、wrap|
|CONC|同edge、前後、同資源/異資源、優先|
|RES|獲得/解放、枯渇、再利用、資源同一性|
|BP|停止、継続、再開、valid/data保持|
|SEQ|ID別順序、重複、欠落、完了|
|FSM|合法状態、遷移、禁止、未定義|
|RST|各状態でassert、解除、実行中、部分reset|
|ARB|競合、優先、fairness、飢餓|
|ERR|異常検出、通知、回復、状態副作用|
|CFG|合法/非法構成、端点、feature依存|
|CDC|非同期相対位相、同期、転送、再収束|
|RDC|reset domain、順序、解除、独立reset|
|CLK|停止、再開、gating、切替|
|PWR|isolation、retention、復帰|
|PERF|負荷、測定窓、latency、throughput|
|END|drain、残留transaction、終了条件|
## 5. 条件分割と探索対象
PartitionProposalはaxis,partitionId,predicate,sourceAnchorRefs,representativeValues,boundaryValues,assumptions,statusを持つ候補。数値端点の重複を除去し、空範囲を勝手に生成しない。DEPTH=1ならempty/fullと1/MAX-1が重複し得る。代表値試験は同値クラス全体の証明ではない。分割の排他/全域が未確認ならunknown。X/Zは型と仕様に従い、禁止刺激の拒否期待を残す。到達不能・禁止・適用除外はv0.28に従い独立。
TargetKey=[requirementId,acceptanceId,profileId,viewpointId,partitionId,caseId|null,expectationId|null,ruleVersion]。義務ID未登録の対象は義務提案キューへ、登録後に生成キューへ移す。キーにモデル名や試行番号を含めない。条件の意味変更はpartition置換。既存義務との対応は一意確認し、曖昧なら統合候補に留める。
## 6. 生成キューと停止条件
CoverageTargetはkey,inputDigest,state,attemptCount,leaseToken,leaseExpiry,resultRefs,diagnosticsを持つ候補。状態はqueued/running/candidate/needs_input/failed/blocked/stale。candidateは形式・根拠検査を通った生成結果であり承認・充足ではない。別にreviewDispositionを派生する。既存85の正式Task状態への対応は統合時に決定。
列挙cursorと新規target登録を同一transactionで保存。キー重複は冪等。workerはleaseをCAS取得、応答はleaseとinputDigestを照合してcommit。失効leaseの応答は隔離。batchの一部応答は対象別に検査し未応答をqueuedへ戻す。空応答、無関係な追加候補、重複候補で未処理キーを消さない。試行上限はfailed、予算停止はpartial。初期候補batch=5、最大試行3（85との整合レビュー要）。手動再開は新attemptを追加し履歴保持。旧scopeの未処理を現行へ自動移送しない。
生成停止条件は全対象に処理結果があること、または明示予算停止。網羅完了は別で、資料不足・未決・未評価・未レビューがないことを必要とする。
## 7. 独立レビュー
Aは原文→要求→義務→期待の順に確認。Bは原文と固定scopeから反例・境界・保持・同時・時間・例外を独立探索し、Aの候補を初回入力に含めない。両結果をunionし、片方のみの発見も残す。判定不一致は人レビュー。根拠なし期待はTBD。RTL観測は仕様の期待値を確定する根拠にしない。
各review target×ruleに finding/no_finding/blocked/not_runを保存。no_findingは検査実施の記録であり完全性証明ではない。正例と故障注入負例で検出能力を測定。AI同一モデルの別呼出は独立した人レビューと同等ではない。
## 8. 集計と完了ゲート
原文、要求、観点、条件、組合せ、生成、レビュー、計画、実装、実行、合格を別軸にする。source denominatorは全棚卸しunit（未取得artifactは別blocked件数）、viewpoint denominatorは全leaf acceptance×profile×17 ID、target denominatorは承認済み固定scopeの既知キー。未知分母はnull。0分母もrate=null。列挙率は除外前の全計画キー、評価率は承認除外後の適用対象、適用未決は評価率の分母から勝手に消さず別表示し完了阻止。
120対象、50候補が40キーをカバーなら生成未処理80。50キーに有効候補なら70。生成候補が全件でも人承認0なら計画充足0（既存承認済みパタンがない例）。24のA/U/N/P/I/E/Sは維持。83のscopeを変更した場合旧分母を保持。完了表示は「固定scope内完了」とする。
## 9. GUI/API候補
Source Inventory画面: 原文単位、分類、要求対応、未取得、根拠。Verification Plan: acceptance×viewpoint表、partition展開、対象別キュー。左原文、右義務/パタン、下独立レビュー。未処理/未決/blocked/旧版を個別filter。分母クリックでキー一覧。AI生成停止後に残件数と再開ボタン。候補API GET /verification/discovery/scopes/{id}/targets と /source-units、POST /verification/discovery/jobs（expectedSnapshotId/profileId/scopeDigest）。既存正式APIへの追加は未実施。
## 10. 受入と残作業
tests/contracts/verification-discovery-cases.jsonの32件は設計契約。正式schema/API/DDL、参照実装、独立oracle、実行試験は未済。観点17 IDへの統一は既存19に合わせた候補修正であり既存データ移行は未実施。

## v0.32 条件分割・高次探索
[詳細契約](../combination-analysis/condition-partition-exploration-contract.md)。整数区間、骨格、transaction同一性、枝刈り、FIFO例を追加。参照計算10ベクタ照合成功、Node runner全体・意味試験26件は未実行。正式統合未済。
## SourceUnit 棚卸しの実行時制限

`source-inventory` は仕様を分割読み込みし、アンカーの区間索引で包含・重複を判定する。同一snapshotの結果を最大2成果物まで再利用し、取得時に原文の版を再検査する。メモリ内の棚卸しは20万行・128 MiBまでとする。単一行が読込窓を超える場合は422を返す。制限を超える資料は未処理として扱う。検査は `test_inventory_scale.py` を使用する。

Workbench の「ツール → 原文棚卸し」から仕様書と状態を選択し、原文範囲へ移動できる。API の任意の `disposition` は `extracted`、`partial`、`unprocessed` を受け付ける。集計値は仕様書全体の値を返し、ページは選択状態に限定する。カーソルは状態を含む検索条件に結び付く。抽出状態は承認や検証実行の状態とは独立する。

## 観点一覧の参照実装

Workbench の「ツール → 検証計画」と GET /api/v1/verification-plan は leaf 要求の受入条件×17観点を表示する。登録義務由来の状態と独立した適用判定台帳の状態を区別する。分母は受入条件数×17。
GET/POST /api/v1/plan-assessment は要求・受入条件・観点・プロファイル・snapshot をキーにローカル台帳を記録する。候補保存には解決済み要求アンカーと理由が必要。別の自己申告者による承認・却下を履歴に追記し、競合する版の書込を拒否する。承認済みの適用・対象外だけを台帳の判定済みに数える。旧 snapshot の判定は引き継がない。本人認証、条件分割の網羅性、検証実行の合格は保証しない。
