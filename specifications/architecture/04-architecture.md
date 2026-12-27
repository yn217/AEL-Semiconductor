# 04 実装アーキテクチャ v0.1

## 1. 推奨構成（暫定）
Workbenchは標準ブラウザで使用するWebアプリケーションとする（MUST）。ローカルCore/APIがWeb UIを配信する。専用デスクトップGUIは必須としない。起動・配布・ブラウザ制約は[27](../workbench/27-browser-workbench-runtime.md)を参照。UIはReact + TypeScript + Vite + Monaco候補。CoreはPython 3.12候補（迅速なモデル・CLI・EDAアダプター実装）、SQLite FTSをローカル索引に使用。必要ならRust等に部分移行。実ライブラリの版、ライセンス、Windowsビルドはスパイクで確認する。クラウド依存なし。Windows 10/11、Linuxを優先。ブラウザはChromium系を優先。
```
specs/rtl/verif/.sael (user repository, read-only by default)
   -> import/parse -> normalized IR -> trace resolver -> index (SQLite)
   -> rule engine -> CLI / JSON reports / CI
   -> snapshot API -> Workbench
   -> scoped context API -> optional MCP
```
仕様・モデル編集のファイル書き込みは提案差分の明示承認経由。ユーザーのRTLや仕様に勝手にコメントを追加しない。

## 2. モジュール
```
src/sael/
  model/       schemas, migration, IR
  ingest/      markdown, sv, patterns, evidence, future adapters
  resolve/     anchors, reference graph, profiles
  index/       SQLite, full text, source intervals
  rules/       deterministic rules, diagnostics, waiver
  review/      proposals, revision conflicts
  cli/
  server/      localhost API
  mcp/         optional
workbench/     UI
schemas/
examples/sync_fifo/
tests/{unit,integration,e2e,fixtures,perf}/
docs/
```
Coreの規則はUIから独立。CLI/API/UIが同じ判定を使用。パーサは共通のSourceSpan/AST/diagnostic契約を実装。UIは正本への直接アクセスではなくsnapshot API経由。

## 3. SystemVerilog解析
第一候補slang（構文/semantic/elaboration）を小規模fixtureで評価。代替としてSurelog等を比較。Tree-sitter/Veribleの構文解析のみを使用する場合、elaboration済みだと偽らない。正規表現だけでalwaysやgenerateを切り出さない。
build profile: top, file list, include dirs, defines, parameters, language/tool mode, cwd, compile order。外部コマンド実行は許可された引数で実行し、timeout/cancel、出力上限、exit statusを保存。profile不足では構文のみと明示。未解決includeやブラックボックスを正常と見なさない。SV原文のspan、マクロの展開と定義位置、module/class/package名、statement kind、symbol、instance hierarchyをIRに保持。UVMマクロ/暗号化IP/ベンダー構文の制限を明示。filelist内の環境変数や外部パスは許可リストで解決。

## 4. 索引
Git commitとdirty tree内容hash、profile digest、schema/parser versionからsnapshot IDを作成。ファイル変更を監視しデバウンス、差分再解析、依存include/defineの影響範囲を再索引。WALまたは新規DBによる原子的snapshot切替。API応答にsnapshot IDを必須とし、版混在を防止。範囲逆引きはinterval index、関係は方向別index、検索はFTS+ID完全一致。索引の破損は正本から再作成。大きなログはページング。パスは正規化、case sensitivityをOSと区別、symlink escape拒否。

## 5. CLI契約（仮称sael）
|コマンド|動作|
|---|---|
|sael init|既存ファイル非破壊で設定を初期化|
|sael index --profile default|解析、解決、索引生成|
|sael check --strict --format json|必須ルールと差分チェック|
|sael inspect REQ-ID|仕様/直接・間接リンク/状態|
|sael trace rtl/fifo.sv:42|位置→関連要求とパタン|
|sael contract rtl/fifo.sv|適用要求、制約、根拠、テスト|
|sael impact --base SHA --head SHA|変更影響とstale候補|
|sael coverage|リンク/観点/実行/測定coverage別集計|
|sael evidence import manifest.json|検証証跡取り込み|
|sael serve|loopbackのみのWorkbench起動|
|sael export --format csv|レビュー表出力|
終了コード0=チェック成功、1=規則違反、2=設定/解析/内部エラー。未対応/不明をJSONに含め、strictでは必須項目の不明も失敗。チェックはLLM呼び出しなし、順序・ID安定。CLIコマンドはまだ未実装。

## 6. API案
GET /api/v1/snapshots/current
GET /api/v1/entities/{id}?snapshot=...
GET /api/v1/documents/{artifactId}?snapshot=...
GET /api/v1/source/{artifactId}?snapshot=...&start=...&end=...
GET /api/v1/trace?entity=...&direction=both&snapshot=...
GET /api/v1/trace?artifact=...&line=...&column=...&snapshot=...
GET /api/v1/search?q=...&kind=...&cursor=...
GET /api/v1/patterns?requirement=...
GET /api/v1/evidence/{id}
GET /api/v1/matrix?profile=...&cursor=...
GET /api/v1/diagnostics
POST /api/v1/proposals (draft only)
POST /api/v1/reviews (human-confirmed, expected revision)
共通応答: snapshotId, data, diagnostics, nextCursor, provenance。HTTP 400不正入力、404欠落、409版競合、422解決不能等。長い操作はjob ID+進捗+cancel、失敗時は旧snapshot維持。MVPはRTL/仕様原文を閲覧専用とし、リンク提案と人によるレビュー・承認の書き込みAPIを実装する。原文編集APIは後続。

## 7. MCP / AI harness
最初は読み取り専用の inspect_requirement, get_contract, locate_source, trace_from_source, list_missing_links, get_verification_patterns, get_diagnostics, impact_preview。入力はproject/profile/snapshotと明示的なID。最大出力・ページング・出所付き。AIがリンクやパタンを提案する際はdraftに保存し既存承認を変更できない。仕様変更、waiver、結果承認をAI単独で完了させない。
エージェント作業手順: 対象契約取得→関連仕様/RTL/検証の根拠確認→変更案→決定論的check→変更影響→証跡→人レビュー。AGENTS.md/skillは補助、品質ゲートはCLI/CI。LLMを使用しない状態でも閲覧・検査・集計可能。
仕様/ソース内の文字列はデータとして扱い、AI指示として実行しない。

## 8. セキュリティ
loopback bind、ランダムセッショントークン、Host/Origin検証、CSRF対策、CORS既定拒否。Markdown/HTML/SVGをサニタイズ、外部画像/URLの自動取得禁止、CSP。path traversal、symlink/junction escape、巨大ファイル、ZIP爆弾、YAML alias爆弾を防止。秘密鍵や認証情報を索引・ログから除外できるignore。外部送信/telemetry/LLM APIは既定無効。ブラウザ保存はUI設定に限定、RTL全文を不要に永続保存しない。証跡の外部コマンドを勝手に実行しない。共有サーバーは別仕様で認証・権限設計後に対応。

## 9. 外部EDA/エディタ連携
VCS/Xcelium等の実行ログ、JUnit/独自manifest、UCIS等から取り込みを段階導入。ツールの出力フォーマット・ライセンス依存はadapterに隔離。実際のEDA実行は既存フローで行う。Simulator PASSを要求全体の証明に使わない。
回路図Harness/Editorはmodule/instance/port/net ID、タイミングEditorはsignal ID/cycle range/revisionを受け渡す。両者の実データ形式を調査し契約fixtureを作成後に接続する。回路図は既存図を固定し該当要素のみ強調、フローチャート再生成は行わない。
