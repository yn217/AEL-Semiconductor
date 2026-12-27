# v0.95 M2 共通データモデル・型付き参照・DB制約

状態: 正式化候補 / 基準 main `6257b184b3269e3dd7ff94751e89649276cc6738` / 2026-12-17。
対象: [v0.93 型・状態・保存先](m2-type-state-storage-contract.md) §3.1–2、[v0.94 共通受付・公開復旧](m2-request-publication-contract.md)。M2 の小規模手動登録・検証を対象とし、M3 探索や M4 AI の前倒しはしない。現行 v1、原文、RTL、候補 Schema/OpenAPI の変更は行わない。

## 1. ID・参照同定

|識別子|範囲|規則|
|---|---|---|
|Project / Snapshot / Profile|プロジェクト境界、索引の読取り単位|要求の project/profile と選択 snapshot のメタデータを照合。profileId 単体では他 project を特定しない|
|Record ID|同一 project の正本の論理ID|既存10 kind と候補10 kind の間でも衝突を拒否。大文字・小文字の変換、タイトルでの自動同定は禁止|
|ResolvedRecord|取得済み snapshot 内の行|projectId, snapshotId, profileId, entityId, kind, revision, contentDigest を Core の内部型に束縛。公開 JSON に新 field を勝手に要求しない|
|Local ID|親レコードの内部|axis/partition/output、operation phase、interaction occurrence/step/expectation 等。親の ID・revision と合わせて解決。同名の別親へ検索を広げない|
|Base snapshot|登録・レビュー根拠|候補の baseSnapshotId は作成時の根拠。索引の snapshot_id と常時一致するとは限らない。現在のスコープでの利用は鮮度規則で判定し、古い根拠を書き換えない|
|Digest|内容または意味の指紋|contentDigest と semantic/evaluation/review digest は別の用途。ハッシュ一致だけで承認・同一 ID を意味しない|

候補 revision は 1..9007199254740991、増加は Core の CAS で管理し上限到達時は更新を拒否する。ordinal、探索件数等の canonical 非負十進文字列は整数への暗黙変換禁止。比較は桁数、同桁の ASCII 順で行う。受信時に JSON 型も検査する（SQLite の INTEGER affinity は数値文字列や整数相当の REAL を変換し得るため DB の typeof だけで生の入力型を保証しない）。v1 の既存 revision に候補上限を遡及しない。

## 2. 型付き参照表

全行で同一 project/profile の認可済み読取り対象を使用する。過去版に明示的に結びつく参照は当時の snapshot/revision/digest で履歴解決し、現行の根拠として用いるには再確認する。

|出発点|解決先の型 / 追加条件|検査|
|---|---|---|
|候補各種 sourceAnchorRefs（ネスト含む）|Anchor、原文範囲が利用可能か|Core|
|componentRef / location.componentRef|Component、instancePath の階層と一致|Core|
|DecisionTable axes/outputs の domainRef、Operation phases.domainRef|DomainDefinition、clock/phase 整合|Core|
|Operation resourceRefs|ResourceDefinition|Core|
|Interaction domainRef、step/temporalRelation.domainRef|DomainDefinition、異なる domain を単一 edge と見なさない|Core|
|Interaction occurrences[].operationId / phaseId|OperationDefinition、当該 operation 所有の phase|Core + 派生 DB の operation FK|
|Interaction occurrence.stepRef / relation from/to/fromEnd/toEnd|当該 interaction の step / occurrence|Core|
|Interaction resourceBindings[].resourceRef|ResourceDefinition、座標・ラベルの同定|Core|
|ResourceDefinition / ObservableDefinition.domainRef|DomainDefinition または schema で許された null|Core|
|ExplorationPlan tableRefs / operationRefs / interactionRefs|DecisionTable / OperationDefinition / InteractionCase|Core|
|GapRecord.requirementRefs|Requirement|Core|
|GapRecord.targets.decision_cell|DecisionTable、axis partition 選択と output の所属|Core|
|GapRecord.targets.interaction_expectation|InteractionCase、同じ case の expectation|Core|
|GapAction.gapRef / gapRevision / gapDigest|GapRecord、版・digest 一致または明示的履歴|Core|
|GapAction.previousActionId、派生 gap head_action_id|GapAction または許可された null。同じ gap、順序、循環禁止、承認済み head のみ|Core + head の型FK|
|CaseAssessment.target|DecisionTable の case または InteractionCase|Core|
|CaseAssessment.previousAssessmentId|CaseAssessment または null。同じ対象・axis と有効範囲、循環禁止|Core|
|Review / Waiver / EvidenceRun|既存各契約の有効対象・鮮度|Core。候補 kind を既存 loader が許可するとは仮定しない|
|DomainDefinition.resetRefs / GapAction.relatedRefs|現候補 schema は ID のみ。参照先の許容 kind・関係の明文化が未決|正式化 blocker。任意の ID を成功扱いしない|

参照の解決結果は Core 内部で resolved / missing / wrong_kind / scope_mismatch / revision_mismatch / digest_mismatch / ambiguous / unsupported を区別する候補とする。これは既存 API の enum や Anchor.resolution を改変する指示ではない。表示時は既存診断に変換し、単一の「未関連」へ畳み込まない。
- 新規登録の必須参照が不正なら変更一式を拒否する。未解決の原文範囲や情報不足を記録する仕様上の unknown/undefined は構造上の壊れた参照とは別。
- 既存の正本を読む際の欠落や曖昧性は診断し、現行の評価・承認から隔離。原文の自動修正や暗黙の別 ID への結合は禁止。
- 権限なしの参照では対象の存在・kind を外部へ漏らさない。入力エラーと認可結果の詳細な公開マッピングは正式 API レビューで確定する。

## 3. 派生DBの候補選択

[型付き index DDL](../../contracts/db/combination-index-typed-candidate.sql) は従来候補の**置換案**。新規隔離DBに index-v1.sql を適用後、旧 combination-index-candidate.sql の代わりに適用する。旧候補と重ねて実行してはならない。本番 DB・正式 loader は変更しない。

|対象|候補制約|
|---|---|
|record → comb_record|一意複合キー (snapshot_id, entity_id, kind, revision, content_digest)。候補行に全キー一致を要求。revision 範囲、digest 小文字64hex を検査|
|comb_record → comb_table/operation/interaction/gap|固定 kind 列 + CHECK + (snapshot_id, entity_id, kind) 参照。呼出側の kind 偽装も拒否|
|comb_gap → head_action_id|null 許容、非null は GapAction のみ。同じ gap の Action かは Core|
|comb_case/cell/occurrence/pair|現候補の同一snapshot・親行参照を継承。phase/output/occurrence の実在及び意味関係は Core|
|snapshot|読取り時 project/profile を先に確定。外部指定 scope をそのまま SQL join に流さない|

型ごとの trigger ではなく複合 FK を選択した理由は宣言的に依存を点検でき、挿入・更新の両方を守れるため。代償は追加の一意索引と固定 kind 列の容量。型付き参照を使用する query は明示列指定とし、旧 SELECT * の列順契約を仮定しない。性能測定は別工程。
DBが検査するのは索引行間の一致であり json 本体の kind/revision/digest、原文、意味、権限との一致ではない。Core が正本を validate して digest を計算し同じ値で双方を作る。SQL の json_valid は schema validation の代用ではない。候補 sidecar を正式 v1 record loader に渡さず、採用候補アダプタに限定して索引用共通行を作る。

## 4. 永続作業DB

[scope 付き作業DDL](../../contracts/db/combination-work-scope-candidate.sql) は別の空 DB 用置換案。work_request が別 project の run を指せる旧候補に対し (project_id, run_id) 複合 FK を追加。plan_revision / run_revision / item revision / attempt_no / attempts の格納範囲も制約する。request ID 共通受付は v0.94 の durable registry が責任を負う。work_request はローカル結果であり registry の代用ではない。
別DBの snapshot/profile/plan revision/input digest は Core が凍結入力と照合。run の再起動、lease、依存グラフ循環、request予約、世代公開は従来契約どおり別受入で確認する。作業DBは派生索引のように削除・再構築してはならない。

## 5. ロード・公開・巻戻し候補

1. Core が認可と scope を確定、正本・候補を別 loader で読む。ID 重複、型、参照と local ID の一意性、履歴/現行を検証。循環を許さない関係を検出。
2. 新規世代の派生DBを作る。各接続で foreign_keys=ON を確認してから書込トランザクションを開始。snapshot → 共通 record → comb_record → 型別親 → 子の順。参照先の未解決行を仮IDで埋めない。候補 DDL の user_version=2 は旧候補と共通であり、manifest の DDL 識別/ハッシュを併用して variant を識別する。
3. commit 前に foreign_key_check と Core の意味検査、commit 後に整合・件数・digest と読み取り再試験。新世代が未完成なら公開しない。既存 partial/failed 診断規約を維持し、完全とは表示しない。
4. 正本の公開と派生索引の世代切替は v0.94 に従う。公開済み新正本の索引失敗を旧正本に巻き戻したことにしない。index_pending として新しい索引を再生成する。古い世代の結果は旧版表示に限る。
5. 作業DBは将来の正式移行時に停止・永続バックアップ・スキーマ識別・事前検査・ローカルトランザクション・復旧リハーサルを要求。跨 project の旧行や範囲超過は隔離・報告し勝手に修復しない。v0.94 予約と公開済み結果を照合。単純な旧ファイル復元で公開済みリクエストを失わない。現時点で live migration は未定義かつ禁止。

## 6. 検証・残件

`python3 tests/contracts/check_m2_typed_storage.py` は SQLite インメモリの対照試験。SQLite 3.55.0 で17テスト成功（旧候補での誤登録を2件再現、新候補の型・版・digest・scope・revision・正常登録を検査）。fixture の JSON は DB 制約専用プレースホルダであり正本 Schema 有効性を主張しない。製品API、Core 意味検証、正式DB移行、並列 writer、複雑グラフ退役、実性能は未実行。

|残件 ID（本書のローカルID）|内容|ゲート|
|---|---|---|
|M2-MODEL-01|resetRefs / relatedRefs の参照先確定、全ネスト参照表の独立網羅レビュー|正式型採用前|
|M2-MODEL-02|JSON 型・ID・履歴参照の Core 実装、既存/候補の union・移行版設計|正式 Schema/API 前|
|M2-MODEL-03|意味検証（phase、case内ID、同一gap、依存循環等）と負例 fixture|M2受入前|
|M2-MODEL-04|v0.94 registry DDL、複数DB障害注入、実データ移行・復旧・退役試験|正式DB採用前|
|M2-MODEL-05|型付き索引の作成時間、容量、UI検索応答、旧クエリ互換の計測|M2受入前|
|M2-MODEL-06|正式 API エラー対応、旧版と現行の表示、関連線とAI候補の誤表示防止|M2受入前|

既存拡張60候補の登録完了とは区別する。今回の試験成功で上記の独立承認・製品実装・M2 検証完了を宣言しない。
