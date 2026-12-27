# v0.94 解析エンジン・技術選定統合契約（候補）
04/11/90、EXT-145/146、v0.90〜93を補完。DEV-001の選定試験を定義する。既存MVP範囲、schema、APIを変更しない。ライブラリ実行・ライセンス・現行版確認は未実施。

## 1. 技術選定候補
|領域|第一候補|比較対象|採用条件|
|---|---|---|---|
|Core|Python 3.12|Rust/C++/TypeScript|Windows/Linux配布、型契約、性能|
|HTTP|FastAPI|Starlette等|OpenAPI互換、loopback安全性|
|SV frontend|slang/pyslang|Surelog/UHDM|原文span、型、elaboration、SVA|
|構文補助|Verible/tree-sitter|frontend構文出力|不完全ソース閲覧、意味解析と区別|
|Markdown|markdown-it-py|他のsource-map対応parser|日本語、表、CRLF、精密span|
|PDF/Word|PyMuPDF/pypdf、python-docx候補|別adapter|原文位置、表、ライセンス、欠落検出|
|式|専用typed evaluator|Lark等のparser|12/90文法、任意精度、4-state|
|有限条件|直接列挙|BDD/SAT|独立oracle一致|
|制約|Z3候補|SAT solver、BDD|bitvector、整数、証明scope|
|形式|Yosys/SymbiYosys候補|商用formal adapter|対応SV subset、変換忠実性|
|索引|SQLite FTS5|既存索引最適化|v0.92、実行計画|
Pythonを初期候補とする理由はadapter/CLI/型モデルの開発容易性。hot pathは測定後Rust/C++へ限定移行。UIはReact/TS/Vite/Monaco候補を維持。全候補は未承認。ライセンス・依存配布・オフライン導入・実版を記録し採否を決める。

## 2. 段階
M0 fixture UI、M1 source map/構文/参照/索引/決定論的基本検査、M2 手動条件表・有限列挙・動作ペア・レビュー、M3 elaboration/型付き式/solver/自動探索、M4 AI抽出と外部連携、M5監査統合候補。M1の構文adapterを完全elaborationと称さない。M2 predicateTextは実行しない。solver導入をMVP必須化しない。

## 3. Pipeline
FreezeManifest→Acquire→Preprocess→Parse→Resolve→Elaborate（対応時）→Normalize→Graph→AnchorResolve→Index→CheckPlan→Evaluate→Validate→Publish。各stageは入力digest、adapter版、capabilities、成果物、診断、未処理scopeを返す。上流不完全時は必要な下流のみblocked。構文エラーでも安全な原文閲覧を維持。正本編集は別承認経路。
AnalysisRequest={context,manifestRef,stage,capabilityRequirements,limits,dependencyRefs,attemptRef}。
AnalysisResult={inputDigest,stage,executionState,completeness,artifactRefs,diagnostics,unsupportedScopes,dependencyRefs,engineRef}。
論理型候補。executionStateと解析完全性、設計適合、DUT検証結果を分離。

## 4. SV意味IR
CompilationUnit、Definition、Symbol、Type、Instance、Port、Net、Variable、Expression、Statement、Process、Assignment、Property、ClockEvent、Connection、DependencyEdgeを候補型とする。frontend native IDは内部限定、永続anchorと区別。型はpacked/unpacked dimensions、signed、4-state、幅、enum/struct/interface、解決状態。式はcontext/self determined width、cast、符号拡張、切捨てを明示。原文spanはmacro定義/呼出/展開、include、非連続範囲を保持。
always_comb/always_ff/always_latch、blocking/NBA、continuous assign、generate、parameter override、package/import、interface/modport、bindをcapability別に評価。未対応構文は範囲付きunknown。UVM factory/config/sequenceの実行時挙動を静的解析で確定しない。暗号化IP/blackboxは境界と仮定を明示。

## 5. 依存解析
辺種別=data/control/clock/reset/enable/structural/temporal、方向、bit slice、guard、instance、phase、確度、根拠span。driver/loadを分離。FF境界と組合せ依存を区別。多重driver、動的index、alias、inout、未解決blackboxは保守的可能辺。SCCは循環候補でありdeadlockや実タイミング違反の証明ではない。CDC/RDCはdomainと同期構造を別解析し、静的候補をsignoff扱いしない。

## 6. 仕様文書
Markdownはblock/inline/table cell/source span。PDFはpage/bbox/抽出順、Wordはparagraph/run/table cellと原本版。抽出不能、OCR候補、結合セル、脚注、図内文字は別診断。原文に存在しない要求を自動確定しない。自然言語→要求/条件/期待/時点/例外の候補を生成し人承認。承認済みtyped式だけ機械評価。原文と構造化要求の対応を保持。

## 7. 条件と時間
合法領域 D、承認仮定 A、適用条件 Ci、期待 Ei。穴は D∧A∧¬(∨Ci)、重複は D∧A∧Ci∧Cj、競合は同一観測/時点の期待が同時充足不能な場合。優先規則は承認済みのみ。空領域は診断し自明PASS禁止。小規模は全列挙、大規模はpartition/BDD/SAT/SMT候補。2-state solverへX/Zを無断変換しない。4-state符号化は独立oracleで検証するまでunsupported。
時間モデルはstate S、input I、transition T、observation O、domain/edge/pre/sample/post。BMCは初期条件とk遷移の範囲を明示。SAT反例は独立再評価、UNSATは当該範囲のみ。非有界証明は別契約。timeout/unknownをPASSにしない。複数clockの順序、reset、fairness、環境制約は明示し、非同期を単一cycleに縮約しない。

## 8. AIと決定論的検査
機械: schema/参照/幅/符号/接続、条件穴、重複、既知遷移反例、証跡版、未処理義務。
AI候補: 暗黙要求、例外、自然言語矛盾、動作意図、観測不足、新規検証観点。AIの候補には原文根拠、対象scope、反証条件を要求。50件生成を完了条件にしない。独立inventoryと未処理frontier、観点別探索、重複判定、反証レビューを使用。AIはcheckerや期待値を勝手に変更して合格を作らない。LLMなしでも基本検査可能。

## 9. 増分・実行隔離
EXT-146の正負依存、compile order、include/macro/package/generate/bindを追跡。source mapと意味cacheを分離。未知依存はprofile全量。並列workerは凍結入力、lease、attempt、resource limitsを保持。外部parser/solverは引数配列、許可path、timeout、出力上限、子process終了、network既定禁止。クラッシュはpartial/error、旧snapshot維持。cache有無/並列順で意味射影一致を確認。

## 10. DEV-001 選定スパイク
SP01 Windows/Linux clean install・offline起動、SP02 FIFO span日本語/CRLF/macro、SP03 parameter/generate/interface/package elaboration、SP04 SVA sampling/unsupported、SP05 malformed RTL/blackbox、SP06 Markdown表と原文位置、SP07 SQLite FTS5、SP08 OpenAPI/loopback、SP09 10k行解析・100万行project測定、SP10 dependency license/SBOM、SP11 cancellation/process cleanup、SP12 全量/増分一致。
各候補についてversion/build/OS/commands/input hash/raw output/elapsed/RAM/limitations/license/decisionを保存。必須機能の欠落は代替候補または明示scope縮小をレビュー。性能だけで意味誤りを許容しない。既存DEV-001完了条件を置換しない。

## 11. 受入候補（未実行）
ENG-U01〜36: 01原文span、02 CRLF、03 Unicode、04 macro定義/展開、05 include順、06 package shadow、07 parameter、08 generate、09 interface、10 bind、11 signed幅、12 NBA、13 X/Z、14 dynamic index、15 FF境界、16 multi-driver、17 blackbox、18 UVM静的限界、19 SVA sampling、20 文書表、21 抽出欠落、22 未承認式拒否、23 条件穴、24 同期待重複、25 競合、26 空領域、27 SAT witness再評価、28 bounded UNSAT、29 timeout、30 異domain、31 reset介入、32 増分同値、33 parser crash、34 旧attempt拒否、35 AI候補非PASS、36 CLI/API/UI一致。独立oracleと正常/故障対照を必須。未実行はPASSにしない。

## 12. 残作業
候補の実版・ライセンス・Windows配布確認、スパイク実行、IR正式schema、frontend比較、solver意味変換、独立レビュー。既存契約は変更なし。次回v0.95 テストデータ・独立Oracle統合。
