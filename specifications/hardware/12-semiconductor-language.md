# 12 半導体専用仕様記述言語・型体系 v0.3

## 1. 目的と段階
人が読む原文を保持しつつ、AI/CLIが仕様の条件、幅、時点、適用構成を解釈できる構造を定める。RTL生成言語ではない。MVPは02/08/09のYAMLレコード、参照・型・原文・受入条件の検査に限定する。Componentの `extensions.semiconductor` v1 に限り、UInt/Int/Bool/Enum parameter、profile override、clock/reset domain、portのBits幅式を実装済みとする。下記の他の回路型・式は引き続き拡張仕様であり、未実装構文を評価済みと表示しない。

## 2. 文書形式
YAML 1.2のJSON互換サブセット。UTF-8、LF/CRLFを許容、1ファイル1レコードまたは明示records配列、schemaVersion必須。重複キー、タグ、alias/anchor、merge、実行コード、外部URL参照は拒否。数値IDは禁止。レコードIDは大文字英数字とハイフン/アンダースコア、profile名は大小英数字とハイフン/アンダースコア/ドット。IDは一意、削除後も再利用不可。
仕様原文と構造化正本のauthorityは08に従う。入力の曖昧な型変換は禁止（例: "0"を整数に変換しない）。未知フィールドはエラー、明示されたextensions以下だけ許容し、未知拡張は評価しない。内部IRは決定論的なキー順・UTF-8・正規化JSONでdigestを計算。原文のhashとは別管理。

## 3. 型定義

### レコードの一括格納

この形式は後続拡張であり、MVPではdocs/19の単一レコード契約を優先する。

JSON sidecar は単一レコードに加え、`{"schemaVersion":1,"records":[...]}` を受け付ける。
一括形式の外側はこの2フィールドのみとし、配列は1～10,000件、ファイル全体は4 MiB以下とする。
各要素には通常のレコードスキーマを適用する。要素のスキーマ違反がある場合はファイル全体を拒否し、
診断に配列位置を含める。IDの一意性は他ファイルを含むプロジェクト全体で検査する。
増分更新ではファイルの内容ハッシュを再利用判定に使い、変更された一括ファイルを再検証する。
スキーマは `schemas/record-bundle.schema.json` に定義する。
|型|意味|制約|
|---|---|---|
|Bool|仕様上の二値条件|X/Zを暗黙にfalseとしない|
|Int|数学的整数|任意精度、オーバーフローなし|
|UInt|非負整数|負数禁止|
|Bits<N,S,L>|幅N、signed属性S、2/4-state L|N>0、暗黙切詰め禁止|
|Enum|明示列挙値|異なるEnumの比較禁止|
|Quantity<U>|単位付き値|次元一致が必要|
|Ref<K>|kind Kへの安定ID参照|型・存在・profile検証|
|Array<T,N>|固定要素数|N>0、範囲外禁止|
|Record|型付きフィールド|必須項目と任意項目を区別|
|Text|自然言語|実行・真偽評価不可|
|Unknown|未決、情報なし|ゼロ、空文字、falseと異なる|
Quantityの単位: bit, byte, Hz, s, cycle, W, J, mm2。接頭辞 k/M/G/m/u/n/p を明示。cycleはclockDomainと結合し、異なるdomainのcycle数を直接加算しない。bit/byteの変換は8bit=1byteを明示。帯域bit/sとbyte/s、理論値と測定値を区別。整数幅の評価結果、元の幅式、構成、評価不能理由を保存。

## 4. 回路モデル
### Component extension v1 実装範囲
`schemas/record.schema.json` のComponentに限り、`extensions.semiconductor` は `schemaVersion: 1`、完全性フラグ付きparameter集合、clock/reset domain、port集合を持つ。parameterはUInt/Int/Bool/Enumで、profileの `parameterOverrides` を型・値域と照合する。portのBits `widthExpr` は整数、parameter名、括弧、単項符号、`+ - * / // %`、および`clog2`/`ceil_div`/`min`/`max`関数の安全な部分文法を評価する。式長256文字・AST128 node・深さ24に制限し、Python `eval` は用いない。`rtlArtifactId`/`rtlModule`が対で指定されたComponentは、対象SystemVerilogの完全なL1 ANSI module port indexとprofile parameter値を用いてport名・方向・幅を照合する。さらに`rtlTopModule`/`rtlInstancePath`が対で指定された場合、profileのorderedSourcesを上限付きL1 indexで読み、明示されたinstance path、named port接続集合、parameter override後の値を検査する。検査結果はCLI inspectとHTTP entity readの `typedComponent` にparameter、導出port幅、Hz換算周波数、module/instance照合を公開する。

instance照合は明示された階層名の経路に限り、named connectionのport名集合、空接続、対応module parameterの値を検査する。実際のsignal expressionからsource端子を解決して幅/方向を伝播するelaborationではない。positional/wildcard connection、generate index経路、非ANSI/interface port、解釈できない式、ordered sourceのpartial/未対応RTL解析はunsupportedとしてblocking診断にする。Portの符号・state性、Operation/Invariantの評価、CDC/STA、機能証明は含まず、これらを確認済みと扱わない。

|kind|規範的なフィールド|
|---|---|
|Component|ports、parameters、instances、operations、clock/reset domain参照|
|Instance|definitionRef、parentRef、instanceName、parameterOverrides、profile|
|Port|direction、dataType、widthExpr、clockDomainRef、resetDomainRef、protocolRef|
|Signal|dataType、scopeRef、domainRef、role|
|Net|driverEndpoints、loadEndpoints、sliceMapping、netKind|
|ClockDomain|clockRef、frequency/period、edge、relationToParent、gating|
|ResetDomain|resetRef、polarity、assertion/deassertion方式、対象domain|
|Register|dataType、resetValue、updateCondition、updateOperation、resetPolicy|
|Memory|depth、dataWidth、read/write port、readLatency、collisionPolicy|
|FSM|stateType、resetState、states、transitions、illegalStatePolicy|
|Operation|trigger、guard、reads、writes、effects、observations、exceptions|
|Invariant|scope、condition、predicate、sampling、assumptions|
|Constraint|metric、operator、limit、unit、conditions、measurement|
|Protocol|roles、channels、transfer condition、ordering、backpressure、reset|
宣言された回路構造は設計意図であり、RTL解析で取得した事実と別レイヤー。接続はインスタンス端子への明示参照、幅とsliceの対応を保存する。tri-state等の例外を除き、複数driverは診断対象。階層定義とインスタンスのIDを分離。同一定義を異なるparameterで使用可能。

## 5. 構造化例
以下はOperationなど未実装回路型の設計案。MVPの正本形式に混ぜる場合はunknown extensionとして非評価。Componentの回路型は限定的な `extensions.semiconductor` v1 を使用する。
```yaml
schemaVersion: 1
id: OP-FIFO-WR
kind: Operation
title: 書き込み受付
revision: 1
lifecycle: draft
owner: fifo-design
profiles: [default]
componentRef: CMP-FIFO
trigger: {clockDomainRef: CLK-FIFO, edge: rising}
guard:
  language: sael-expr-v1
  text: "rst_n == 1 && wr_en == 1 && full == 0"
reads: [SIG-WR-EN, SIG-FULL, SIG-WR-DATA]
writes: [REG-WR-PTR, MEM-FIFO]
effects:
  - targetRef: REG-WR-PTR
    value: {language: sael-expr-v1, text: "wrap_inc(wr_ptr, DEPTH)"}
    timing: {phase: post_update, offsetCycles: 0}
requirements: [REQ-FIFO-003-A]
```
識別子は当該scopeのsymbol表から一意解決し、IDへの対応をIRに保存。式の例は演算子の全実装を保証しない。別operationによる同時更新は優先条件を明記し、勝手な実行順で解決しない。

## 6. 式言語 sael-expr-v1（拡張）
Textとは別フィールド。実行は専用ASTインタープリタのみ、eval/シェル/ファイル/ネットワークは禁止。
```ebnf
expr = or ;
or = and , { "||" , and } ;
and = equality , { "&&" , equality } ;
equality = relation , { ("==" | "!=" | "===" | "!==") , relation } ;
relation = sum , [ ("<" | "<=" | ">" | ">=") , sum ] ;
sum = product , { ("+" | "-") , product } ;
product = unary , { ("*" | "/" | "%") , unary } ;
unary = ("!" | "-" | "~") , unary | primary ;
primary = literal | identifier | identifier , "(" , [ expr , { "," , expr } ] , ")" | "(" , expr , ")" ;
```
整数は10進、ビット値は幅付き表記（例 8'hff、4'b10xz）、文字列はEnum参照に限定。関数は固定組込み min/max/ceil_div/clog2/wrap_inc/is_known/prev 等から版付き許可リスト。任意ユーザー関数やループなし。Intの除算はゼロ方向丸め、余りは被除数符号、負数のceil_divは非対応。clog2(0)はエラー。Bitsの算術は明示cast/幅指定機能が定義されるまで非対応。4-state等価/論理のX/Z伝播を型検査と評価仕様に含め、未知結果はunknown。暗黙の幅変換と符号混在は禁止。===/!==は4-stateの比較、通常==/!=は未知があればunknown。仕様の意図をSystemVerilogの全演算子互換と称さない。

## 7. 時間・並列性
観測点を (domain, event, cycleOffset, phase) で指定。phase=pre_sample/sampled/post_update。cycleOffsetは基準eventからの非負整数、prevは過去サンプルの明示参照。posedge Nのsampledと同edgeのNBA更新後は別。異なるdomain間は同期・handshake・時刻窓で関係づけ、固定cycleでの到着を無根拠に保証しない。
Operationのguardは同じ基準サンプルで評価、effectsは対象位相へ同時に適用する設計意図。複数書込みが競合する場合は排他・優先・merge規約を必須とする。未定義優先順位を解析器が決めない。条件付きlatencyはmin/maxと負荷・構成・backpressure条件を記録。

## 8. 構成と検査
profileはtop/defines/params/filelistを含む04のbuild profile。仕様側parameter domain、合法値、default、制約式を別管理。profileごとに参照、幅、端子方向、型、domain、未定義条件、矛盾候補を検査。設計ルールの形式検査と機能証明を分離。正式なCDC/STA/合成結果は外部証跡。
言語診断: LNG-001不明型、LNG-002幅/符号不一致、LNG-003単位不整合、LNG-004不明参照、LNG-005評価不能、LNG-006domain不一致、LNG-007更新競合、LNG-008不明文法。未知はPASSとしない。
受入: 型エラー、幅0、単位不一致、異domain cycle加算、未決parameter、4-state unknown、複数更新、構成差を個別テスト。評価器実装前は式を表示するだけであり、検査結果を偽造しない。
