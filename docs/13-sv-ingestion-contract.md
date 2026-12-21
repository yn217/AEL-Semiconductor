# 13 SystemVerilog / UVM / SVA 解析アダプター仕様 v0.3

## 1. 解析段階
L0: ファイル閲覧（原文のみ）、L1: 構文AST・span、L2: symbol/type/参照解決、L3: profile別elaboration。L0/L1で解析できた場合もL3済みと表示しない。MVPはL1を必須、L2の利用可能範囲を検証。M3でL3とUVM対応を拡大。L1候補はpyslang 11.0.0に固定し、Windows/Python 3.10で同期FIFOの構文ノードとASTアンカー再配置を確認した。Linux、マクロ/include、各構文カテゴリ、性能の技術スパイクは未完了。
アダプターは parse(profile, snapshot) -> ParseResult を返し、ツール版・実行引数digest・解析段階・診断・対象ファイル集合を明示。

## プロファイル展開

`python elaboration.py --project examples/sync_fifo --profile default` で実行する。比較ビューの階層からも展開を要求できる。pyslang の別プロセスで top、define、parameter、generate、instance array を評価し、確定した階層・型・パラメータを原文定義へ対応付ける。構文階層と展開階層は別表示とする。展開結果は snapshot ごとに再利用し、画面へは50件ずつ返す。

登録済みの literal include を一時ディレクトリに配置する。絶対パス、親ディレクトリ参照、マクロによる include は拒否する。条件付き include も事前登録が必要。入力32 MiB、階層20,000件、深さ32、ポート合計100,000件、実行20秒を上限とする。上限到達やコンパイルエラーは状態と診断を表示する。巨大なSoCは対象IPのプロファイルで展開する。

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

### UVM 構文参照

登録済みの `uvm` / `test` のSVファイルは Workbench の「UVM 構造」から参照できる。

```powershell
python uvm_adapter.py --project <project> --artifact ART-UVM
```

classとextends、task/function、covergroup/coverpoint、property/sequence、呼出、マクロ位置を索引化する。既知UVM基底への一意なローカル継承はrole候補を表示する。名前とスコープで検索し、原文範囲へ移動できる。

マクロ本体、include、条件付きコンパイル、パッケージ間の継承、factory override、virtual dispatch、config_dbの実行時値は解決しない。構文診断数と条件付きコンパイルの有無を表示する。8 MiB・30,000項目を上限とし、結果は100件ずつ返す。

## 7. SVA解析
property/sequence、assert/assume/cover、label、clock event、disable iff、overlapped/nonoverlapped implication、delay/repetition、sampled value functions、bind scopeを識別。式・前件・後件・時点を別spanにする。サポート外の構文はunknown。disable iffの評価と同期resetの設計意図を混同しない。実行結果のattempt、fail、vacuity、formal assumption、proof depthは解析結果と別の外部証跡。

### SVA 構文参照

比較対象を SVA に切り替え、「SVA 構造」からクロック、disable iff、含意の前件・後件、遅延・反復・サンプリング関数の原文範囲を開ける。名前付きpropertyは同一スコープで一意な宣言への参照を表示する。マクロと条件付きコンパイルは未評価。

大きなファイルでは SVA 構造の「モジュール内の行」に行番号を入力して表示する。境界索引を共有し、その行を含む一つの module を解析する。結果には対象範囲を表示し、ジャンプ先はファイル原文の行・列を使用する。全体および選択モジュールの解析上限はそれぞれ 8 MiB。package や checker 単独の範囲選択は未対応で、対象外や曖昧な行は解析を拒否する。

```powershell
python sva_adapter.py --project <project> --artifact ART-SVA
```

8 MiB、10,000項目までを背景索引化し、50件ずつ取得する。ネストした時相式の補助一覧は先頭16件。構文診断がある場合は表示し、実行時のサンプリングや証明結果は EvidenceRun で確認する。

## 8. 技術スパイク受入
Windows/Linuxで同じfixtureのspanとsymbolを比較。最低fixture: 通常FIFO、同名信号の別module、複製assign、CRLF/UTF-8、macro/include、parameter 2構成、generate、SVA、意図的構文エラー。L1必須項目が欠ける場合は採用保留。候補パーサの版、ライセンス、配布、未対応、速度を記録し、代替候補を同じfixtureで比較する。
SV-AT-01: 文字範囲の独立oracle一致。
SV-AT-02: 同じmoduleの2instanceで幅/parameterを混同しない（M3）。
SV-AT-03: 構文エラーでも旧結果を現行と表示しない。
SV-AT-04: macroの展開/定義/呼出の原文参照。
SV-AT-05: UVM factoryの静的候補と実行証跡を区別（M3）。
SV-AT-06: SVAの前件/後件とサンプリング時点を区別。
## 設計単位索引の同時取得

複数の代入を含む `assign a=b, c=d;` の候補検索では各代入式を独立した原文範囲として扱う。単一代入では従来どおり文全体を表示する。読取り依存は各式に結び付ける。`tests/test_rtl_candidate_search.py` で書込み先、読取り元、原文範囲、下流探索を確認する。

同一snapshot・Artifactのmodule境界走査は一つの処理を共有する。待機側は自身のキャンセルで停止できる。走査担当がキャンセルした場合は部分索引を公開せず、待機側は再試行できる。別Artifactの走査は共有ロックを保持せず実行する。対象試験は `tests/test_sv_unit_singleflight.py`。

SV構文索引は、構文ノード走査・位置変換・索引構築の途中でキャンセルを確認する。ネイティブパーサーの構文木生成中は中断できない。キャンセルされた索引は公開せず、再要求で構築する。対象試験は `tests/test_sv_build_cancel.py`。

RTL の「定義へ」はバッククォート付き呼出から、プロファイルの orderedSources と登録済み literal include にある一意の無条件 `define` 原文候補へ移動できる。include は親ファイルのディレクトリと includeDirs の登録パスだけを照合する。条件付き・循環・未登録・曖昧な include、条件付き定義、再定義、`undef`、プロファイルの defines、順序不明では解決しない。対象は1ファイル32 MiB、合計64 MiB・256回の読み込みまで。展開結果の意味解析は行わないため、画面には候補と表示する。`python -B -m unittest discover -s tests -p test_sv_macros.py` で位置と曖昧性を確認できる。

コメント、文字列、エスケープ識別子内のバッククォートはプリプロセッサ命令として扱わない。実際の未対応マクロ・include は引き続き解析を拒否する。対応する単独ディレクティブを空白化する際は原文のバイト位置を保持する。`tests/test_sv_adapter.py` の `test_literal_backticks_do_not_disable_source_anchors` で全体解析と単位解析を確認する。

全体SV索引はsnapshot内で同一Artifactの構築を共有する。保持は最大16 Artifact・合計20万ノードのLRUとし、退避後は必要時に再構築する。レビューとRTL作業計画も同じ取得経路を使用する。
