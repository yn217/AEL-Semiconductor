# 38 データパス・数値演算仕様 v0.11

## 1. 目的・適用範囲
整数・固定小数点・浮動小数点演算の設計意図とRTL、参照モデル、検証ベクトルを比較する。
M3の拡張設計。MVPの左右比較を優先し、既存schema v1には無断追加しない。型候補: DataFormat, NumericOperation, PipelineStage, ErrorBudget, ReferenceVector。全レコードに安定ID、snapshot/profile、原文anchor、review stateを持たせる。候補と承認、仕様意図とRTL抽出事実、検証計画と実行証跡を分離する。

## 2. 数値契約
operand/resultごとにwidth、signedness、encoding、fraction bits、scale、zero point、lane order、packingを明示。中間演算幅、累積幅、丸め（tie規則含む）、飽和/ wrap、overflow/underflow、例外、無効値を別属性にする。浮動小数点はformat、NaN/Inf/subnormal、signed zero、exception、rounding、FTZ等の対応範囲を明示。未対応をIEEE準拠と表示しない。
演算の数学的定義とビット正確な定義を分離。12の型付き式で表現できないものはText/外部参照モデルとして保持し、未評価とする。参照モデルの版、依存、精度、seed、入力digestを記録。任意コードを自動実行しない。
## 3. パイプライン
stageごとの演算、入力/出力幅、valid/ready、latency、initiation interval、stall/flush/reset、bubble、transaction IDを記述。latency固定と可変、受理から出力提示と出力受理を区別。並列lane、reduction順序、累積の丸め位置、mask、tail処理を明示。stall中のデータ/タグ保持を独立義務化。
## 4. 検証観点
0、±1、min/max、境界前後、符号組合せ、carry、overflow、丸めtie、飽和、累積長、lane順序、mask、連続入力、stall/flushを列挙。浮動小数点の特殊値は適用範囲に応じ追加。誤差は絶対/相対/ULP/bit exactを区別、0近傍の相対誤差規則を明記。平均誤差だけで最大誤差要求を合格にしない。
## 5. GUI
左に演算仕様と式、stage表、データ型/幅の一覧。右にRTL式、参照モデル、ベクトル、SVA。選択したoperandのbit sliceを両側強調。下段に入力→中間値→期待→実測の表、16進/符号付き整数/実数切替。回路図は17の既存連携を利用し元図を維持。
## 6. 評価fixture
signed INT8積をsigned INT16で表現、4項の数学的和をsigned INT18で保持する仮仕様。[-128,-128,-128,-128]同士の積和は65536。INT16累積なら誤りを検出する。別fixtureで右shift 1のnearest-evenを定義し、3→2、5→2、-3→-2、-5→-2。演算途中の切詰めと最終量子化を区別。実行結果ではなく独立oracle候補。
## 7. 受入
NUM-AT-01 幅/符号不一致。02 積和境界。03 正負tie丸め。04 saturationとwrap区別。05 stall時のstage保持。06 未対応浮動小数点条件をunknown表示。07 仕様式/RTL/ベクトルの双方向比較。08 参照モデル改版で証跡stale。

## 8. 詳細実装契約 v0.22（後続拡張案）
### 8.1 データ型
DataFormat {width,signed,encoding,fractionBits,scale,zeroPoint,laneCount,laneOrder}; NumericOperation {operandRefs,resultRef,mathDefinition,intermediateFormats,rounding,overflowPolicy,exceptionPolicy,referenceModelRef}; PipelineStage {inputRefs,outputRefs,acceptEvent,produceEvent,stallRule,flushRule,latency,ii}; ErrorBudget {metric,limit,domain,zeroReferencePolicy}。
共通ID、snapshot/profile、instance、原文anchorは89/19に従う。
### 8.2 解析規則
数学的値と段ごとのbit精度を分離。整数積和は値域の積/和から必要幅を計算。nearest-evenは絶対値の商qと余りrで2rと除数を比較しtieかつq奇数で増分、最後に符号を戻す。飽和とwrapを別規約。浮動小数点の特殊値・FTZ・丸めは採用範囲のみ。90の未対応Bits算術は外部oracleまたは未評価。
Coreで判定しUIで重複実装しない。根拠不足はunknown。
### 8.3 組合せ探索
min/max/0/±1、tie前後、累積長、mask/lane、overflow、accept×stall、valid×flush、reset×出力提示。値、valid、tag、保持、例外を別期待。
33〜35に登録、09の義務へ対応付ける。未探索と対象外を区別。
### 8.4 GUI・連携
stage表、operand幅、式/RTL/参照モデル、入力・中間値・期待/実測、radix切替。
20の版固定APIと共通Viewerを使用。正式型/APIは別レビュー。
### 8.5 受入（仮fixture、未実行）
- NUM-D01: INT8 -128同士4積の和65536。
- NUM-D02: nearest-even 3,5,-3,-5→2,2,-2,-2。
- NUM-D03: 仮INT8飽和128→127とwrap→-128。
- NUM-D04: stall中tag/data保持。
- NUM-D05: NaN規約未定義をunknown。
