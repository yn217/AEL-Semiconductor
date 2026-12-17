# 90 式評価・条件解析エンジン v0.16

## 1. 範囲
P0。12/33/35/41を補完する初稿。既存MVPとschema v1の規範を維持し、拡張は契約レビュー後に導入。

## 2. データ契約
型候補: TypedExpr, EvalContext, EvalResult, Partition。stable ID、snapshot/profile、provenance、入力digest、診断を適用可能な範囲で保持。仕様意図、候補、実行証跡を分離。

## 3. 機能要求
リテラル、論理、比較、算術、bitwise、slice、concat、条件演算を段階対応。SVの幅・符号・X/Zと仕様言語の意味を混同しない。pre/sample/post、domainを明示。

## 4. 処理・異常系
型付け→対応演算検査→評価→根拠保存。4-state値と解析unknownを別型にする。自然言語は承認済み式への変換が必要。条件分割は境界・重複・穴を保持。
未対応・未判定・失敗を成功扱いしない。版変更時は依存結果をstale化。原文と履歴を保持。

## 5. Workbench・連携
20の版固定APIを再利用し、対象範囲、根拠、診断、未対応を表示。正式型/APIは実装前レビュー。AI候補は承認なしに正本変更不可。

## 6. 受入
- SYS-90-01: 8bit unsigned 255+1を8bit結果と拡張結果で区別。X比較、signed比較、幅不明を独立試験。
- SYS-90-02: 異snapshot/profileの混用を拒否。
- SYS-90-03: 失敗・中断・未対応を明示し、既存正本を保護。
- SYS-90-04: 独立oracle、再現手順、実行証跡を保存。未実行は合格にしない。

## 7. 未決事項
正式schema/API、実装、実fixture、性能・受入測定は未実施。初稿。

## 8. M3 式解析・型検査・評価詳細（v0.19、レビュー案）
### 8.1 対応範囲と互換性
12のsael-expr-v1 EBNFを初期文法とする。90の冒頭にあるbitwise/slice/concat/条件演算は後続拡張候補であり、現行文法に存在すると解釈しない。Bits算術は12の規定通り明示cast・幅指定契約確定までunsupported。RTLの式はSV adapterが解決済みの型と変換を提供する別経路。仕様式をSV互換と称さない。M2のpredicateTextは実行しない。
### 8.2 AST
ExprNode {id,kind,sourceSpan,children,typeRef,resolution,provenance}。kind=literal/ref/unary/binary/call。literalはBool/Int/UInt/Bits/Enum/Quantityを型付きで保持。Intは任意精度10進文字列、Bitsはwidth,signed,logicStates,digits（MSB→LSB、0/1/x/z）。RefはsymbolRef,domainRef,phase,cycleOffset。operatorは文法の許可リストのみ。callは関数名、引数、関数仕様版。式の型と評価値を別管理。
EvalContext {snapshotId,profileId,scopeRef,event,domainRef,phase,cycleOffset,bindings,inputDigest,limits}。bindingsはsymbolRefと時点の組で一意。EvalResult {status,value?,typeRef?,diagnosticRefs,dependencyRefs,inputDigest}。status=value/unknown/unsupported/error/limit。valueのBitsにX/Zがあることと、評価器が値を得られないunknownは別。
### 8.3 処理順
字句解析→構文AST→scope解決→型推論/検査→対応演算確認→依存抽出→評価→診断。全ASTを型検査してから評価する。未承認の自然言語変換は実行対象外。入力に任意コード・ファイル・ネットワーク参照を許可しない。深さ128、ノード数10000、Bits幅4096を暫定上限候補とし、超過はlimit（実測後決定）。
### 8.4 演算の意味
|演算|許容型|結果・異常|
|---|---|---|
|+,-,*|Int/UInt（同一型）|任意精度、UInt負結果はerror|
|/,%|Int/UInt|0除算error、Intはゼロ方向丸め、余りは被除数符号|
|<,<=,>,>=|同型Int/UInt、同幅同符号Bits（既知値）、同次元Quantity|Bool、X/Z比較はunknown|
|==,!=|同型、同幅同符号Bits|X/Zがあれば12に従いunknown|
|===,!==|同幅同符号Bits|X/Zも文字値として比較、Bool|
|!,&&,|||Bool|Bool。Bitsの暗黙truth化は禁止|
|~|Bits|各bit反転、0↔1、x/z→x（提案）|
|min/max|同型Int/UInt|引数1以上|
|ceil_div|非負Int/UInt、正の除数|整数切上げ|
|clog2|正整数|ceil(log2(n))、1→0|
|wrap_inc|非負整数x,正整数depth|0<=x<depthなら(x+1)%depth、それ以外error|
|is_known|評価済み値|BitsのX/Zの有無を判定。入力欠落はunknown|
|prev|明示domainと時点|過去サンプル欠落はunknown|
Boolのunknown伝播は三値論理候補（false AND unknown=false、true OR unknown=true、それ以外unknown）。error/unsupported/limitは短絡で隠蔽しない。Enumは同一Enum型のみ比較。Quantityは12の単位換算を用い、cycleはdomain一致必須。Bitsの拡張算術は将来仕様で幅・符号・overflowの契約を定めてから有効化。
### 8.5 条件分割
Boolはfalse/trueとunknown評価を分離。整数境界kは合法domainに応じて k-1/k/k+1 と範囲を抽出。Enumは各値。交差分割の網羅性と排他性は別判定。複数出力の更新は同一pre/sampleから評価してpostへ適用。競合writeは優先/merge根拠がなければ未定義候補。別domainの時点を自動補間しない。
### 8.6 診断と受入
EXPR-D01 Int 255+1=256、Bits算術はunsupported。EXPR-D02 -7/3=-2、-7%3=-1。EXPR-D03 4'b10xzの===自己比較true、==はunknown。EXPR-D04 BoolとBits暗黙変換拒否。EXPR-D05 未取得refとX値区別。EXPR-D06 clog2(0)、0除算、範囲外wrapをerror。EXPR-D07 異domain cycle加算拒否。EXPR-D08 不許可関数、巨大ASTは拒否/limit。EXPR-D09 同時更新競合を自動解決しない。
