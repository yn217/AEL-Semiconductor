# 20 API・索引DB・CLI実装契約 v0.4

本書、api/openapi.json、db/index-v1.sql は04/11を詳細化するMVP契約。OpenAPIの汎用object部分は19のrecord schemaで追加検査する。DDLは正本ではなく再構築可能な索引設計。未実装の段階でAPI稼働を宣言しない。

## 1. API
全閲覧リクエストは snapshot と profile を指定（current取得のみsnapshot不要）。snapshotはprofile固有。別profileの指定は409。一覧は cursor/limit で最大500件、順序はIDを含む安定順。cursorはsnapshot+filter+sortに結び付ける。traceはentity(+fieldId)またはartifact+line+columnのどちらかを指定。複数指定・欠落は400。sourceのstart/end行はinclusive、SourceSpanの末尾exclusiveとは異なる。範囲外、未解決、アクセス禁止を区別。
文書ブロックはsourceSpanと要求IDを持つ。実際のMarkdown描画は原文と対応し、blocksだけで元文書の全表現を再現したと主張しない。文書原文はsource APIから取得できる。TraceResultには直接/間接、path、role、解決とレビュー状態を含む。空集合は検索成功かつ該当なし。部分索引・不明はdiagnosticsで明示。
Componentレコードに `extensions.semiconductor` v1 がある場合、entity readはprofile適用後の型付きparameter値、Bits port幅、clock周波数とRTL照合結果を `typedComponent` として返す。RTL照合は宣言されたANSI module interfaceとの名前・方向・幅比較に加え、明示path指定時にorderedSources内のinstance経路、named port集合、parameter override値を検査する。実signal expressionのbindingや伝播幅、機能正当性は保証しない。未対応・partial parseは一致結果を返さずblocking診断となる。
書込はexpectedSnapshotIdとprofile必須。レビューではtargetDigestも照合。サーバー側で内容検証、明示確認済みの人の操作だけ承認。ローカルのセッショントークンは本人性の証明ではない。共有環境は未対応。
HTTP 400=構文/引数、401=未認証セッション、403=操作禁止、404=不存在、409=版/構成/競合、422=モデルや関連の検査エラー、500=内部失敗。エラーをHTTP 200+空データで隠さない。
loopback限定、Host/Origin/CSRF/CSPは04に従う。port 8765は仮の既定値、競合時は明示案内。ジョブAPIは状態取得のみの初期契約。UIからの開始/取消は実装スパイクで契約追加し、取消不可を隠さない。

## 2. 索引更新と保存
snapshotはproject/profile/parser/schema/入力内容digestで同一性を定める。索引作成中は旧snapshotの参照を維持。新DBを作成して検査完了後にアトミック切替、途中の索引をreadyとして公開しない。部分解析の場合はpartialとし診断範囲を保持。旧版の参照有効期間はMVPで現行+直前を最低保持、破棄済みは404と再索引案内。
SQLite foreign_keysを全接続で有効化。DDLの外部キーは解決済みの行を対象とし、存在しない参照を含む入力はrecordと診断に保持、解決済みtrace/anchorテーブルには無理に登録しない。UIでは未解決候補もrecordと診断から表示する。索引の制約で欠落を見えなくしない。
検索は完全ID・symbol一致を最優先、次にFTS5 trigram（日本語含む）。3文字未満は制限付きのprefix/部分検索へフォールバック。SQL値はbind parameter、FTS入力はエスケープ。診断IDも検索可能にする。逆引きはartifact/spanのinterval検索→anchor→trace→requirement。範囲検索の実測次第でR-tree等を検討。
表の集計はCoreで行う。snapshotごとに適用profileが固定されるため、構成違いをJOINしない。FTSの古いsnapshot行は明示削除。SQLiteの版/JSON/FTS5 trigram対応とDDL実行はDEV-001で検証する。未対応環境では明示エラーかテスト済み代替実装。

## 3. CLI共通
実行形式: sael [--project PATH] [--profile ID] [--format text|json] COMMAND。
project省略時はcwdから親へsael.project.yamlを探索、見つからない場合はexit 2。profile省略時はprojectのdefaultProfile。format既定text。stdoutは成果物、stderrは進捗/ログ。jsonはUTF-8、機械出力に色や進捗文字を混ぜない。
|command|引数・動作|
|---|---|
|init|--dry-run, --root PATH。既存ファイル上書き禁止|
|index|--full, --dry-run（入力と影響だけ表示）|
|check|--strict, --rule RULE, --baseline FILE。未解決/適用未決をstrictでblocking|
|inspect|ENTITY [--field ID] [--depth N] [--limit N]|
|trace|PATH:LINE[:COLUMN]、Windowsのドライブ文字を末尾の数値から分離|
|contract|PATH [--line N]。要求・制約候補・関連パタン・診断|
|impact|--base REV --head REV。M3、未実装時は明示unsupported|
|coverage|--by requirement / obligation / pattern。リンク/実行/実測coverageを別集計|
|evidence import|MANIFEST [--dry-run]。schema/証跡/競合検査後に保存|
|serve|--host 127.0.0.1 --port N。既定外部公開禁止|
|export|--output-format csv / json [--output PATH]。書込先確認|
終了コード: 0=処理成功、1=チェック対象のblocking違反、2=設定・解析・内部エラー、130=ユーザー中断。inspect/traceで候補ゼロの場合は成功した検索と未解決を出力上区別し、失敗を空文字で隠さない。CIはcheckの結果で判定。
check JSON: {schemaVersion,snapshotId,profileId,complete,summary:{blocking,errors,warnings,waived},diagnostics:[...]}。complete=falseの場合、strictで0を返さない。schema/型の壊れた入力はexit 2、参照等の規則違反はexit 1。診断順はseverity,ruleId,entityId,artifactId,spanの固定順。日時のような可変メタデータは決定論的比較対象から分離。

## 4. 契約テスト
API-AT-01: profile/snapshot競合、cursor再利用拒否、空結果と部分解析を区別。
API-AT-02: OpenAPI応答検査、record schema検査、Unicode span変換。
DB-AT-01: DDL実行、外部キー、原文範囲逆引き、孤立入力の診断。
DB-AT-02: 索引中の旧版閲覧、失敗時rollback、再構築結果一致。
CLI-AT-01: JSON出力の決定論性、stdout/stderr分離、exit code、Windowsパス。
CLI-AT-02: --dry-runでファイルhash不変、破損・期限切れwaiver・DEMO証跡を区別。

RTL 定義検索は `GET /api/v1/sv-definition` を使用する。artifact、hash、1始まりの line、Unicode column を必須とする。同一モジュールの一意な単純識別子に対して name と半開区間 span を返す。非対応・曖昧な場合は null、版が利用できない場合は 409、検索枠が埋まっている場合は 429 とする。セッション認証を必要とする。

Workbench の `GET /api/browse/{snapshot}/verification/{requirement}?kind=sva` は全候補の `active`、`activeCount` と、承認済み追従先の `followActive`、`followCount` を返す。`verification-ranges` の `approved=1` は承認済みトレースの範囲だけを返す。未指定時は従来どおり全候補を取得する。

### 原文検索の中断

`GET /api/v1/source-search` は任意の `searchId` に小文字の16進32桁を受け付ける。同一ローカルセッションから `POST /api/v1/source-search/cancel` に `{"searchId":"…"}` を送ると協調的に中断する。POST には同一 Origin、セッショントークン、`X-SAEL-Confirm: yes` が必要。中断した検索は 409、混雑時は 429 を返す。中断 ID の保持は件数と時間を制限する。

### RTL ジョブ進捗

GET /api/v1/tasks/rtl/jobs/{jobId}?snapshot=...&progress=1 は候補本文を含まない状態と結果バージョンを返す。compact=1 とは併用できない。画面は状態変更時にコンパクトな候補本文を取得する。
### RTL 設計単位一覧

`GET /api/v1/sv-outline` は `artifact`、`hash`、`start`、`size` を必須とする。設計単位を原文順に最大100件返す。位置は1始まりの行・Unicode列で、同名moduleも別項目として保持する。境界索引は構文・接続の証明を含まない。未対応構文や版不一致は409、取得枠不足は429を返す。

## v0.27 追加機械契約候補
[組合せAPI・永続化契約](../combination-analysis/combination-api-storage-contract.md) は隔離候補。既存API/DDLを変更せず追加path・派生索引・別作業DB・CASを定義。正式統合はREV-02Bでレビュー。

## レビューリンクの絞り込み

`GET /api/browse/{snapshot}/review-traces` は任意の `relation=implemented_by` で実装リンクに限定できる。省略時は全関係を対象とする。AI 独立反証レビューの対象選択では状態を `all` にしてページ取得する。未解決のリンクは計画時に検証する。

Workbench の kind=assertions は SVA・Checker・Coverage をまとめて取得する。kind=sva は SVA のみを返す。範囲取得にも同じ指定を使用する。
# 複数範囲の再配置候補

同じ基準版に属する範囲アンカーは、次の CLI でまとめて照合できます。

```text
python sael.py --project examples/sync_fifo --format json relocate-anchors ART-RTL --baseline examples/sync_fifo/rtl/sync_fifo.sv --anchors ANC-RTL-WR-GUARD ANC-RTL-WR-PTR
```

基準版のハッシュと各範囲のハッシュを検証し、現行ファイルを一度走査します。候補は各16件までです。コメント内の一致も含むため、承認やアンカー更新は行いません。バッチ上限は4096アンカー、異なる検索文字列の合計262144文字です。すべて一意の場合のみ終了コード0を返します。
