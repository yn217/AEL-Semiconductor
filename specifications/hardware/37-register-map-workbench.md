# 37 レジスタマップ・CSR仕様 v0.11

## 1. 目的・適用範囲
アドレスマップとビットフィールドを仕様・RTL・UVM RAL・FWヘッダで比較する。
M3の拡張設計。MVPの左右比較を優先し、既存schema v1には無断追加しない。型候補: RegisterBlock, Register, Field, AddressRegion, AccessPolicy, RegisterEffect。全レコードに安定ID、snapshot/profile、原文anchor、review stateを持たせる。候補と承認、仕様意図とRTL抽出事実、検証計画と実行証跡を分離する。

## 2. 記述契約
RegisterBlockはbase、address unit、bus width、endianness、alignment、instance、profileを持つ。Registerはoffset、width、array count/stride、alias、reset domain、アクセス条件。Fieldはlsb/msb、型、reset value/mask、SW/HW access、reserved policy、enum、source anchor。reset値不明と0を区別。アドレスは任意精度整数、byte/word単位を明示。
アクセス種別はRO/RW/WO/W1C/W1S/RC等を単なる文字列で済ませず、read/writeの副作用、byte enable、許可条件、更新時点を定義する。未定義種別はunknown。shadow、lock、write-once、self-clear、interrupt status、counter、複数word atomicityは個別の規則。
## 3. 競合と検証
SW write、HW set/clear、read side effect、reset、部分writeが同edgeで競合する場合の優先規則を34のOperationへ関連付ける。未定義優先を自動決定しない。アドレス重複、field重複、範囲外、reset値幅、reserved read/write、非法アクセス応答、権限、alias整合、RAL mirror更新を診断。aliasは明示された場合のみ許容。バスエラーと副作用の有無は別期待。
## 4. GUI
左に階層アドレス表と選択レジスタのビット帯（MSB左、LSB右、幅表示）、右にRTL decode/update、RAL、仕様原文、FW定義のタブ。field選択で対応する式と検証checkpointを強調。reset/通常/権限別の表示切替。アドレス表は仮想スクロール、16進/10進切替。欠落fieldをreservedと推測しない。
## 5. 例
32bit STATUS offset 0x10、bit0 IRQ_PENDING W1C、bit[31:1] reservedという評価用仮仕様。HW setとSW W1C同時の優先は明示されるまでTBD。HW set優先を採用した別fixtureでは old=1, clear=1, set=1 → next=1。byte enableがbit0を含まないwriteはclearしないという条件もfixtureに明記する。
## 6. Import
SystemRDL/IP-XACT/CSV/Excelはadapter候補。元ファイル、版、未対応属性、変換警告を保存。UVM RALやRTL生成は本機能の必須範囲外。生成物を仕様正本へ逆流させない。
## 7. 受入
CSR-AT-01 address/field重複と合法aliasを区別。02 reset不明と0を区別。03 W1C/HW set競合の未定義を検出。04 byte enable境界を検査。05 fieldからRTL/RAL/原文へ双方向移動。06 profile別base/strideを混同しない。07 未対応import属性を隠さない。

## 8. 詳細実装契約 v0.22（後続拡張案）
### 8.1 データ型
RegisterBlock {baseBytes,addressBits,busBits,endianness,alignmentBytes,registerRefs}; Register {offsetBytes,widthBits,count,strideBytes,aliasRef,resetDomainRef,fieldRefs}; Field {lsb,msb,resetValue,resetKnownMask,swReadPolicy,swWritePolicy,hwEffects,updateRules,sourceAnchors}。resetKnownMask=0のbitは不明。
共通ID、snapshot/profile、instance、原文anchorは89/19に従う。
### 8.2 解析規則
field幅=msb-lsb+1、範囲外/重複を検査。array要素iのaddress=base+offset+i*stride。空きbitをreservedと推定しない。受理済みSW writeのbyte enable対象bitだけ更新。W1C=old & ~writeData、W1S=old | writeData。RCのclear時点を明示。SW/HW/reset同時更新は同一preから評価し、優先/merge根拠なしなら未定義候補。
Coreで判定しUIで重複実装しない。根拠不足はunknown。
### 8.3 組合せ探索
hit/miss、alignment、権限、byte enable、old値、SW clear×HW set、lock×write、shadow commit×reset、read×HW更新。応答、field更新、非対象bit保持を別期待。
33〜35に登録、09の義務へ対応付ける。未探索と対象外を区別。
### 8.4 GUI・連携
アドレス表→MSB左のbit帯→field規則→RTL/RAL/FW/原文比較。mirrorと実値を分離。
20の版固定APIと共通Viewerを使用。正式型/APIは別レビュー。
### 8.5 受入（仮fixture、未実行）
- CSR-D01: W1C×HW set優先未定義。
- CSR-D02: 仮set優先 old=1,clear=1,set=1→1。
- CSR-D03: byte enable対象外writeは保持。
- CSR-D04: reset不明と0を区別。
- CSR-D05: 明示aliasと偶発重複を区別。
