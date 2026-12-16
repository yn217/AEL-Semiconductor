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
