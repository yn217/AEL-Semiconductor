# v0.99k.2 数値演算・許容誤差比較（候補）
[基本契約](contract-independent-oracle-comparison.md)の詳細化。INT4/8/16/32、UINT、固定小数点、FP32/16、BF16、FP8 E4M3/E5M2、custom float、量子化を対象とする。FP8は形式variant、bias、特殊値、subnormalを明示し幅だけで推定しない。
## 型と演算
整数は任意精度、固定小数点は整数×2^(-fractionBits)。入力、積、累積、出力の幅・符号・丸め位置を独立指定。飽和は表現範囲へclamp、wrapは2^width剰余後に符号解釈。RNEは最近接の偶数、RNAはtieをゼロから遠ざける。RTZ/RUP/RDNは各方向。確率丸めはseedとPRNG版、分布受入を固定し単一値の一致を要求しない。Overflow/Underflow flag、FTZ、NaN、Inf、signed zeroは別契約。
## 比較
bit exactとnumeric exactを分離。有限値は正確な有理数として比較し、暗黙host float丸め禁止。ABS: |a-e|<=atol。REL: |a-e|<=rtol*|e|、e=0では明示規則なしならUNKNOWN。COMBINED候補: |a-e|<=atol+rtol*|e|。負閾値はERROR。ULPは同一形式の有限値を数値順の表現順位で比較し、±0の同一視は明示。NaN/Infは別policy、未定義ならUNKNOWN。期待値未定義はUNKNOWN/SPEC_GAP。
## AI演算
MAC/GEMMは累積順・中間幅・tile端数、Softmaxはmax減算・exp近似・正規化、LayerNorm/RMSNormは分散定義・epsilon・逆平方根、Attentionはscale/mask、GELU/ReLUは近似と境界、量子化はscale/zero point/clippingを固定。Tensor shape/layout/dtype一致を先に確認し、要素判定と集約判定を分離。平均誤差で個別FAILを隠さない。
## GUI
bit/hex/数値、符号・指数・仮数、誤差・閾値・根拠anchor、tensor index、flag、RTL/検証パタンを表示。AI説明は別レコード。
## 受入
固定vector16件を別登録。候補仕様であり正式契約・製品受入は変更しない。比較器・独立レビュー・実行未済。
