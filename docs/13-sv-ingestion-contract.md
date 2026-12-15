# 13 SystemVerilog / UVM / SVA 解析アダプター仕様 v0.3

## 1. 解析段階
L0: ファイル閲覧（原文のみ）、L1: 構文AST・span、L2: symbol/type/参照解決、L3: profile別elaboration。L0/L1で解析できた場合もL3済みと表示しない。MVPはL1を必須、L2の利用可能範囲を検証。M3でL3とUVM対応を拡大。slangは候補であり技術スパイクを要する。
アダプターは parse(profile, snapshot) -> ParseResult を返し、ツール版・実行引数digest・解析段階・診断・対象ファイル集合を明示。

## 2. コンパイル情報
profile: id, topModules, compilationUnits, orderedSources, includeDirs, defines, parameterOverrides, libraryMappings, languageMode, toolMode, allowedEnvironment。相対パスはproject root基準、外部ライブラリは明示allowlist。-f/-F等のファイルリスト解釈は選択したEDAモードの仕様に従い、未対応オプションを警告/エラーとする。ファイル単位コンパイルと一括コンパイルのmacro scopeを区別。include循環、環境変数未解決、構成不足、暗号化IPは診断。
外部プログラム実行は引数配列、timeout、キャンセル、最大出力を設定。ファイルリストに含まれる文字列をshell展開しない。

## 3. 正規化IR
|record|内容|
|---|---|
|SourceFile|artifactId, path, contentHash, encoding, lineMap|
|SyntaxNode|nodeId, kind, parentId, originalSpans, expansionSpans, fingerprint|
|Symbol|symbolId, kind, name, qualifiedName, declarationSpan, scope, type|
|Reference|sourceSpan, symbolId?, access(read/write/call/connect), resolution|
|ModuleDef|symbolId, ports, parameters, declarations, processes, instances|
|Instance|instancePath, profileId, definitionId, parameterValues, parent, generateOrigin|
|Connection|instanceId, port, actualExpr, width/slice, direction, sourceSpan|
|Process|kind, eventControls, reads/writes, conditions, assignments|
|Assertion|kind, label, property, clock, disableCondition, span|
|VerificationNode|class/sequence/task/function/covergroup等、symbolとspan|
|Diagnostic|severity, code, originalSpans, message, affectedStage|
抽出したnodeIdはsnapshot内ID。承認済みトレースの永続IDと同一視しない。永続アンカーは02/10に従う。連結・マクロによる非連続spanを失わない。

## 4. 位置精度
原文のbyte offsetを保持し、1-based Unicode code point行列（末尾exclusive）とMonaco UTF-16を可逆変換する。CRLF、BOM、日本語コメント、絵文字、タブ、最終改行なしをテスト。マクロ定義位置と呼出位置を別々に表示し、展開テキストを原文の架空行として表示しない。include元ファイルを実ファイルとして参照。合成されたAST要素で原文spanなしの場合はgeneratedと表示。
UIは構文のstatement全体、LHS、RHS、条件、個別識別子を区別できる。always_ff全体リンクとif条件式リンクは粒度を別に表示。複数の原文範囲を1つの行範囲に潰さない。

## 5. RTL解析詳細
必須対象L1: module/endmodule、port/parameter/signal宣言、assign、always_ff/always_comb/always_latch、if/else/case、blocking/nonblocking assignment、instance、SVAのproperty/assertion。対応可否を各fixtureで確認し、不足はMVP release gateに報告。L2/L3: package/import、typedef/enum/struct、interface/modport、generate for/if、parameter式、bind、hierarchical ref、part-select/concat、signed/unsigned、implicit net、定数評価。
データフローはread/write/条件制御依存の抽出から始める。複数process、function、array index、alias等で正確性が不足する場合はconservative/unknown。RTLから仕様意図を一意に逆算したと主張しない。CDC/RDCの安全性・STAは専用EDAの結果を使用する。

## 6. UVM解析
M3: class継承、uvm_component/uvm_object、test、env、agent、driver、monitor、sequencer、sequence、scoreboard、subscriber、phase、factory registration/override、config_db、analysis port/TLM、covergroup。静的に解決したclass/method/callと実行時factory/virtual dispatch/config overrideを区別。UVMマクロは展開前後のspanを保持。実行時の実class、test選択、sequence順序はrun manifestやログで確認する。
パタンのstimulusはsequence body/start_item/finish_item/driver等、checkpointはchecker/scoreboard/SVA等にアンカーを分ける。期待値計算と比較処理の両方を追跡できる。テスト名の一致だけでverified_byを承認しない。

## 7. SVA解析
property/sequence、assert/assume/cover、label、clock event、disable iff、overlapped/nonoverlapped implication、delay/repetition、sampled value functions、bind scopeを識別。式・前件・後件・時点を別spanにする。サポート外の構文はunknown。disable iffの評価と同期resetの設計意図を混同しない。実行結果のattempt、fail、vacuity、formal assumption、proof depthは解析結果と別の外部証跡。

## 8. 技術スパイク受入
Windows/Linuxで同じfixtureのspanとsymbolを比較。最低fixture: 通常FIFO、同名信号の別module、複製assign、CRLF/UTF-8、macro/include、parameter 2構成、generate、SVA、意図的構文エラー。L1必須項目が欠ける場合は採用保留。候補パーサの版、ライセンス、配布、未対応、速度を記録し、代替候補を同じfixtureで比較する。
SV-AT-01: 文字範囲の独立oracle一致。
SV-AT-02: 同じmoduleの2instanceで幅/parameterを混同しない（M3）。
SV-AT-03: 構文エラーでも旧結果を現行と表示しない。
SV-AT-04: macroの展開/定義/呼出の原文参照。
SV-AT-05: UVM factoryの静的候補と実行証跡を区別（M3）。
SV-AT-06: SVAの前件/後件とサンプリング時点を区別。
