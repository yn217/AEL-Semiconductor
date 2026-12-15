# 40 クロック・リセット・CDC/RDC仕様 v0.11

## 1. 目的・適用範囲
機能仕様上のクロック・リセット意図とRTL構造、SDC、CDC/RDC/STA証跡を関連付ける。25のEDA連携を補完し解析器を置換しない。
M3/M5の拡張設計。MVPの左右比較を優先し、既存schema v1には無断追加しない。型候補: ClockDomain, ClockRelation, ResetDomain, CrossingIntent, ResetSequence, GatingContract。全レコードに安定ID、snapshot/profile、原文anchor、review stateを持たせる。候補と承認、仕様意図とRTL抽出事実、検証計画と実行証跡を分離する。

## 2. クロック仕様
root/generated/muxed/gated clock、source、周波数範囲、分周/逓倍、edge、位相関係、mode、停止可否、切替条件、lock条件を記述。同期/非同期/関係未確定を区別。周波数が同じだけでは同期としない。clock muxの切替、ICG enable/test enable、停止中の要求、再開時の最初の有効edgeをOperationとして定義。CTS/skew/latencyは25の制約・測定に関連付ける。
## 3. リセット仕様
polarity、assert/deassert方式、対象domain、最小幅、解除順序、同期段数、clock停止時の挙動、初期値/保持/不定、warm/cold/partial resetを記述。reset解除と最初の受付可能edgeを区別。片側reset時のin-flight transaction、FIFO/credit/handshakeの回復規則を要求。未定義を自動初期化で補わない。
## 4. Crossing契約
source/destination domain、信号/バス、方向、転送種別、同期方式、段数、pulse幅/間隔、handshake、Gray制約、data安定窓、reconvergence、reset関係、clock停止条件を保持。2-FF/3-FFは仕様で選択し段数のみで安全判定しない。多bit独立同期とcoherent transferを区別。非同期FIFOはpointer同期遅延とfull/emptyの保守的判定を仕様に従い評価。MTBFは技術条件と計算根拠が必要。
## 5. GUI
Clock/Reset tree、domain別階層、crossing matrix、reset sequence tableを提供。行=source、列=destination、各セルにcrossing数/未判定/診断を表示。セル選択で左に転送・reset仕様、右に同期回路RTL/SDC/EDA報告。非同期領域は低彩度の色分け、文字併用。タイミングはdomain別edge、因果関係、時間窓を表示し共通cycleを仮定しない。waiverは理由、対象、版、期限を表示。
## 6. 評価例
非同期のA/B間で単bit levelを2-FFで受ける仮仕様。source pulseの最小幅が未定義ならpulse転送保証なし。別のreset fixtureではB停止中にreset解除要求が来る場合、同期解除の完了はBのedgeに依存する。停止中に完了したと推測しない。具体的な解除段数と受付時点はfixtureの規則で固定。
## 7. 受入
CRD-AT-01 同周波数非同期を区別。02 2/3段の仕様差。03 multi-bit coherence不足。04 reset解除順序と停止中の未定義。05 reconvergence候補。06 SDC/CDC証跡の版・mode不一致。07 waiver期限。08 domain matrixから原文/RTLへ双方向移動。09 異domain cycle混同なし。

## 8. 詳細実装契約 v0.22（後続拡張案）
### 8.1 データ型
ClockDomain {clockRef,edge,kind,sourceRef,frequencyRange,modeRefs,stopPolicy}; ClockRelation {a,b,relation,phaseConstraint,mode,sourceAnchors}; ResetDomain {signalRef,polarity,assertion,deassertion,targetClockRefs,syncStages,minWidth,releaseCondition}; CrossingIntent {sourceEndpoint,destinationEndpoint,transferKind,syncMethod,stages,stabilityWindow,pulseInterval,resetRelation,clockStopPolicy}。
共通ID、snapshot/profile、instance、原文anchorは89/19に従う。
### 8.2 解析規則
mode別domain関係を検査。同周波数は同期証拠でない。2/3段同期は仕様と構造を比較し安全証明と分離。multi-bit独立同期とcoherent transferを区別。Gray/handshake/pulse/async FIFO別分類。同期解除は対象clock edge依存。reconvergence、ICG enable/test enable、clock mux切替を個別確認。STA/CDC/RDC証跡は25で照合。
Coreで判定しUIで重複実装しない。根拠不足はunknown。
### 8.3 組合せ探索
source/dest clock run/stop、reset、pulse幅/間隔、mode、片側reset×in-flight、停止×解除、mux切替×要求、ICG enable×test enable。MTBFには技術根拠必須。
33〜35に登録、09の義務へ対応付ける。未探索と対象外を区別。
### 8.4 GUI・連携
domain matrix→crossing→同期回路/SDC/原文/証跡。異domain共通cycle禁止。
20の版固定APIと共通Viewerを使用。正式型/APIは別レビュー。
### 8.5 受入（仮fixture、未実行）
- CRD-D01: 同周波数asyncを保持。
- CRD-D02: 2/3段差の診断。
- CRD-D03: pulse幅未記述で保証unknown。
- CRD-D04: B停止中同期解除完了を推測しない。
- CRD-D05: waiver期限・mode・版不一致。
