# EXT-153 レビュー出力契約 v0.86
状態: 候補仕様・未実装。26/30/36/76/80章、19/20の既存契約を優先。EXT-152のEDA証跡を利用し、承認やコメントの正本を新設しない。

## 1. 目的
レビュー時点の仕様・RTL・検証・EDA・指摘・承認を固定し、再現可能な資料を生成する。出力成功とレビュー完了とリリース承認は独立。AI文章は補助であり機械集計や未解決事項を変更できない。

## 2. レポート種別と必須内容
|ID|種別|必須内容|
|---|---|---|
|RV-01|仕様|要求、曖昧性、矛盾、未定義、受入条件|
|RV-02|RTL|要求対応、階層、実装不足、未解決リンク|
|RV-03|検証|義務、テスト、SVA、観測点、未検証|
|RV-04|真理値表|合法条件、期待値、未定義、除外根拠|
|RV-05|動作系列|状態、イベント、並行、競合、探索境界|
|RV-06|変更影響|旧新snapshot、差分、stale、再実行|
|RV-07|CDC/RDC|domain、同期方式、reset、waiver|
|RV-08|EDA|tool版、条件、原本、診断、未解析|
|RV-09|IP統合|接続、幅、parameter、assumption/guarantee|
|RV-10|品質|規則、違反、担当、期限|
|RV-11|検証完了|義務分母、証跡、残存リスク|
|RV-12|リリース|承認、未解決事項、適用範囲、判定根拠|
全種別で対象範囲、版、除外、未取得データ、集計定義を必須とする。

## 3. データ契約
ReviewExportRequest {projectId,snapshotId,profileIds,scopeRefs,reportKinds,baselineSnapshotId?,templateRevision,locale,formats,redactionPolicyId,expectedRevision}。
ReviewDataset {datasetId,snapshotId,sourceDigests,policyRevision,queryRevision,rows[],universeRefs,excludedRefs,diagnostics,createdAt,digest}。
ReviewRow {rowId,kind,subjectRef,requirementRefs,rtlRefs,verificationRefs,evidenceRefs,anchorRefs,reviewRefs,threadRefs,status,freshness,applicability,reason,owner?,dueDate?}。
ReviewPackage {packageId,datasetDigest,templateDigest,generatorVersion,artifactManifest,approvalRefs,exportStatus,classification,createdAt}。
原文アンカーはartifact ID、revision、digest、spanを保持。行番号のみで同一性を判定しない。出力用IDは既存stable IDを参照。論理型であり正式schemaの変更は別レビュー。

## 4. 集計・判定
義務単位の排他的状態: pass/fail/unknown/not_reviewed/partial/waived/not_applicable。freshnessはcurrent/staleの独立軸。staleなPASSは現行完了分子に含めない。
対象全集合U、根拠付き対象外X、適用集合A=U-X。各状態の件数合計は|A|と一致。未確定適用性はunknownとして残す。waivedはPASSに加算しない。分母0はN/A、探索分母不明はunknown。
例: U=120、X=20、A=100、現行PASS=80、FAIL=5、unknown=5、未レビュー=5、waived=5ならPASS率80%。指摘0件でも未レビューがあれば完了不可。リンク承認、コメント解決、検証成功、リリース承認は別状態。
探索範囲が有限の場合、深さ・cycle上限・parameter・seed・未探索領域を併記。未証明の網羅性を断定しない。

## 5. 出力形式
HTML: オフライン閲覧、検索・絞込、仕様/RTL/検証の対応箇所表示。任意scriptや外部通信を禁止し、固定viewerのみ。
PDF: 版、ページ番号、表見出し反復、長文折返し、図の凡例、参照ID、付録索引。切り捨て禁止。
XLSX: Summary/Requirements/Verification/Findings/Evidence/Exclusions/Manifest。IDは文字列、数値と単位は別列、式注入防止。行数上限超過は分割しmanifestに記録。
Markdown: GitHub向け相対参照と表。CSV: UTF-8、引用符処理、列schema、式注入対策。JSON: schemaVersion付き構造化正本の出力表現。ZIP: manifestと選択成果物、hash一覧、欠落一覧。
全形式は同じ固定datasetから生成し、表示制限による省略は明示。機密区分に応じて原文の代わりにID・digestのみ出力可能。redactionによる欠落は隠さない。

## 6. GUI
レビュー出力画面: 種別・snapshot・profile・階層・対象範囲・形式・機密ポリシー選択→プレビュー→確認→生成→検証→取得。既存左右比較画面から選択要求を追加可能。
プレビューに件数、分母、未レビュー、stale、対象外、出力予定容量、欠落を表示。フィルタされた資料を全体レビューと表示しない。出力履歴から元snapshotへ戻る。古い資料には現行との差を明示するが原本は変更しない。

## 7. API候補
reviewExport.listTemplates, preview, start, getJob, cancel, getManifest, downloadArtifact, verifyPackage, compareDatasets, listHistory。
preview tokenは入力digest・権限・template revisionに束縛。start時に再検査。download時にも認可。idempotency key同一異入力は409。cursorはdatasetに束縛。
論理テーブル: review_export_job, review_dataset, review_dataset_row, review_export_artifact, review_export_manifest, review_export_audit。既存Review/Thread/Evidenceを参照し承認正本を複製しない。

## 8. 処理・再現性
queued→collecting→validated→rendering→verifying→published。failed/cancelled/partialを区別。固定snapshotの参照をpinし、編集中の現行版を混入させない。必要資料欠落はpartial、正式完了資料として公開不可。診断用partial取得は明示表示。
安定sort、固定locale/timezone、template/generator版、font識別子、入力digestを保存。datasetのcanonical serializationで意味同一性を検証。PDF等の生成時刻・内部metadata差によるbyte差と意味差を区別。
stagingから原子的公開。キャンセル後の公開を拒否。出力後にmanifestのhash、件数、参照、機密除外を検査。

## 9. セキュリティ・性能
project権限、原文閲覧権限、出力権限を独立検査。外部URL・画像自動取得禁止。HTML/Markdown escape、CSV/XLSX formula injection防止、ZIP path安全性、ログ機密抑制。AI説明生成は明示許可された範囲のみ。
streaming集計、DB索引、ページング、worker生成、巨大表分割、snapshot単位cache。cache keyに権限・redaction・template版を含む。暫定目標: 10万行の集計済みpreview p95 500ms、生成中UI応答p95 100ms。未計測。全件生成時間は形式別fixtureで測定し後続確定。

## 10. 異常コード
RV-E01 snapshot_missing、E02 revision_conflict、E03 incomplete_dataset、E04 unresolved_reference、E05 permission_denied、E06 template_incompatible、E07 format_limit、E08 render_failed、E09 hash_mismatch、E10 cancelled、E11 redaction_failed、E12 resource_limit、E13 incompatible_baseline、E14 unknown_universe。既存公開物を破壊しない。

## 11. 受入試験（未実行）
AT-153-01 全形式で同一dataset件数。
02 版変更中も固定snapshot維持。
03 指摘0・未レビューありで完了不可。
04 stale PASSを現行分子から除外。
05 waiverとPASSを区別。
06 分母0と不明を区別。
07 除外根拠なしを対象外にしない。
08 フィルタ資料の範囲表示。
09 旧版アンカーの正しい参照。
10 仕様/RTL/検証/EDAの双方向参照。
11 異条件EDA比較を拒否。
12 コメント解決で承認変化なし。
13 AIが未解決行を削除できない。
14 PDF表の欠落・文字切れ検査。
15 XLSX行数超過の分割。
16 CSV式注入防止。
17 HTML外部通信・script注入防止。
18 機密原文がredaction後に残らない。
19 manifest改変を検出。
20 cancel/crashで正式公開なし。
21 権限変更後の取得拒否。
22 同入力のcanonical dataset一致。
23 10万行性能計測。
24 partial資料の明示。
独立oracleで集計、原文参照、レンダリングを検証。実行証跡なしにPASSとしない。

## 12. 実装順
P0 既存schema/集計規則照合、P1 dataset固定とmanifest、P2 JSON/Markdown/CSV、P3 HTML viewer、P4 PDF/XLSX、P5 変更影響・EDA統合、P6 権限/redaction、P7 性能・独立受入。既存MVPを拡大しない。正式承認ワークフローは既存契約を再利用する。


## 13. 詳細化：固定データセットと出力境界（v0.86）
本節は1〜12節の実装判断を補う候補規約。19/20や66の承認・検証正本を変更しない。形式に依存しないdatasetを先に検査し、レンダラは読み取り専用とする。

### 13.1 スコープ・入力固定
ExportScope = {snapshotId, profileIds, instanceRefs, obligationRefs?, selectionMode, filterRevision, includeEvidenceKinds, baselineRef?}。
selectionMode = whole_project / selected_subtree / explicit_selection / filtered_view。選択なしをプロジェクト全体に拡張しない。profile×instance×obligationの組を一意キーとし、同一RTL moduleの複数instance、同一義務の異構成は別行。複数テスト・複数AI回答は子レコードであり分母を重複加算しない。
snapshotに含まれないレビュー更新、AI回答、後着ログは取り込まない。別保管のデータは取得開始時のrevision/watermarkを固定し、入力版と取得条件をmanifestに残す。版固定ができないソースは診断として明示し、完全資料としない。
出力画面で「現在の絞込」「選択範囲」「全体」を選択。見ている範囲と出力対象を件数・対象ID・階層・profile一覧で照合する。背景で索引更新があってもpreviewとstartのdigestが変われば再previewが必要。

### 13.2 投影順序と抽出行の意味
1. 認可済みscopeの全集合Uを既存義務台帳から列挙する。未登録義務をRTLから勝手に正本へ追加しない。全集合の確定度も保存。
2. 正本の適用判定、検証状態、鮮度、承認済みwaiver、証跡参照を収集し、重複・矛盾・参照不明を診断する。
3. 承認済み対象外のみXに移す。根拠不足・適用未決・相反する状態は除外しない。
4. A=U-Xの各義務に表示集計用effectiveStatusを一つ付ける。これは既存状態を変更する新規正本ではない。
5. 既存Signoff gateの計算結果を参照し、出力側で承認を再計算・変更しない。redactionは最後に専用投影を作る。
   
| 条件 | effectiveStatus | 備考 |
|---|---|---|
| 承認済み適用外 | X | 根拠と有効範囲必須、Aに入れない |
| 適用不明 / 証跡矛盾 / 参照検証不能 | unknown | 原状態を保持 |
| stale または鮮度unknown | unknown | 旧FAIL/PASSを履歴列に残す |
| 現行の承認済みwaiver（適用範囲・期限一致） | waived | 元FAIL等を別列に保持 |
| 現行の確定状態 | pass / fail / partial / not_reviewed / unknown | 既存正本に従う |
| waiver無効・期限切れ | 元の現行状態、判定不能ならunknown | 無効waiverでPASSを作らない |
   
Uのキー重複は黙って集約せず、dataset invalid。完全なUが不明の場合、取得分だけの件数を示しても正式PASS率はunknown。分母0はN/Aであって100%ではない。集計粒度を義務単位・checkpoint単位・coverage bin単位で明示し、異なる粒度を加算しない。割合は整数分子/分母を保持し表示のみ丸める。stale件数・未分類件数・未取得件数は独立軸であり排他的状態合計に二重加算しない。
   
### 13.3 半導体レビュー資料の構成
| セクション | 必須列・図・参照 |
|---|---|
| 仕様→RTL→検証対応 | Requirement ID、対象profile/instance、原文span、RTL式/行範囲、Pattern/Checkpoint、結果、欠落理由 |
| 真理値表 | 条件順、4-state値、入力/状態、期待値、合法・禁止・未定義、除外根拠、行ID |
| 動作組合せ | cycle/domain、event ID、同時/先後、対象signal、期待・観測の別、探索bound、反例ID |
| EDA | 固定run、tool/adapter版、compile digest、条件、原本位置、未解析、単位 |
| 変更影響 | 基準→対象のID対応、追加/削除/変更/対象移動、変化した依存、stale・再実行要否 |
| AI判断 | 質問/回答ID、判断分類、provider/model表示と取得由来、根拠、反例、未確認、鮮度、人の採否 |
| 承認 | 66のbaseline/gate/decision参照、権限・適用範囲、waiver、未解決事項 |
   
回路図は95章の元図digest・overlay・選択要素IDを保存し、タイミング図はclock domain/cycleまたは絶対tickと単位、期待図/観測波形を区別する。静的PDFの抜粋に対しても元図/波形範囲に辿れるIDを付す。全図をスクリーンショット一枚にまとめて原文参照を失わない。
   
AI判断欄はEXT-156〜160の右/下ドックで選択中の結果を参照可能とする。出力操作は配置設定や下書きを変えない。認証済みサブスクリプションAIの手動/許可済みCLI取込結果を利用し、出力時に外部AIを再呼出ししない。手動申告モデルは自己申告、AI判断は候補と表示。相反する回答も別行として残し、回答なしを一致と判定しない。人の採否、実行証跡のPASS、AIの判断を混同しない。
   
### 13.4 バージョン比較
比較キーは承認済みstable ID対応＋profile/instanceの対応。文言や行番号の近似だけで変更前後の義務を結合しない。対応不明はunmappedとし、added/removedと確定しない。比較状態 added/removed/changed/unchanged/unmapped/incompatible。
分母変更（追加・削除・適用変更）と同一義務の状態遷移を別表にする。共通義務の現行PASS→stale PASSはregression候補として提示。EDA条件の相違、異profile、異coverage定義は比較不能または異条件の並列表示。率だけの増減から改善/退行を結論しない。

### 13.5 Manifest・再現性・アクセス
CanonicalDatasetはkey順、行sort（profileId, instanceRef, obligationRef, rowId）、型、UTF-8、数値の精度を明記する。順序に意味がある配列は並べ替えない。欠落/空/unknownを区別。datasetDigestは正規化datasetのSHA-256とし、実行ID・出力時刻等の非意味属性を除外する対象を版で固定する。
manifestには datasetDigest、sourceDigests、scopeDigest、policyRevision、redactionDigest、templateDigest、generatorVersion、locale、time zone、formatごとの仕様版、artifact path/size/hash、export classification、未出力件数/理由、承認参照を含める。manifest自体のhashは別の検証記録に置き、自己参照させない。hash一致は改変検出であって発行者署名やリリース許可ではない。署名が求められる場合は既存署名方針と別契約レビューを要する。
   
内部完全版・内部限定版・外部共有候補は別package。外部共有/生RTL/ログ/AI原文は既定で許可しない。行の可視性と原文の可視性を分け、存在自体が機密の場合は件数も秘匿する。秘匿対象のID、digest、ファイル名、リンク、図中文字、注釈、PDF metadata、XLSX hidden sheet、ZIP、キャッシュを検査対象とする。秘匿後に表示件数が限定される場合は「権限限定・全体判定不可」を表示し、秘匿総数を漏らさない。
権限判定をpreview/start/publish/downloadで再確認する。権限変更は取得拒否し、既に取得済みのファイルを遠隔回収できるとは表示しない。HTMLは外部通信なし、テンプレートへの未信頼入力は文字列として描画。リンクは許可されたローカルrelative pathのみ（外部URLは不活性テキスト）。CSVでは先頭の空白/制御文字の後に=,+,-,@がある文字データを安全な文字列にする。XLSXでは明示string cellとし、元の数値型とは分ける。ZIPは絶対path、親参照、重複展開先、symlink等を拒否。

### 13.6 Job遷移・異常処理
preview tokenは利用者・project・scope・データrevision・policy・template・期限に束縛。競合時は開始せず差分表示。idempotency keyは利用者とproject単位。同一key＋同一request digestなら元jobを返し、相違は409。
集計後にimmutable datasetを保存。必要形式の一つでも検証不合格なら正式packageを公開しない。診断用partialは別manifestと明示した取得操作に限る。verifying→publishedのcommit時にcancelとCAS競合を判定。published後のcancelは拒否し、公開停止・再発行は履歴を残す。失敗再試行は同じ固定datasetを指定可能だが、異なるtemplate/policyでは新job。
   
### 13.7 操作受入の追補（未実行）
- AT-153-25: 二つの同名module instance×profileを分け、複数テストで分母を増やさない。
- AT-153-26: 適用不明、対象外根拠なし、失効waiver、旧FAILを正しく分類。
- AT-153-27: 未確定全集合で見かけの率を確定値にしない。
- AT-153-28: AI回答の異版・相反・自己申告・人採否を独立表示し、右/下配置とdraftを保持。
- AT-153-29: 真理値表のX/Z、bit幅、動作組合せのcycle/domain、元回路図のdigestを全形式間で保持。
- AT-153-30: 基準と対象の義務増減、適用変更、旧証跡化、比較不能を分離。
- AT-153-31: redaction後のHTML/PDF/XLSX/ZIPに秘匿文字列・metadata・リンクが残らない。
- AT-153-32: preview後の権限変更/版競合を拒否、publishとcancelの競合で二重結果を作らない。
- AT-153-33: previewの抽出条件変更、フォント欠落、印字行欠落、長い日本語/階層名で明示診断。
- AT-153-34: 同一datasetの全形式で行IDの突合、件数、元証跡の対応、欠落区分が一致。
   
集計規則の合成fixtureは `tests/contracts/review-export-vectors.json`、小規模独立参照チェッカーは `tests/contracts/check_review_export.mjs`。実製品の出力、権限、版競合、フォーマット検査、性能・GUIを代替しない。正式schema/API/DDL確定と各レンダラ実装は後続。
