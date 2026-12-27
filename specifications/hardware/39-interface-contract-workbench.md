# 39 IP間インターフェース・接続契約 v0.11

## 1. 目的・適用範囲
階層IP間の接続と通信規約を仕様・RTL・検証環境の間で照合する。
M3の拡張設計。MVPの左右比較を優先し、既存schema v1には無断追加しない。型候補: InterfaceDefinition, Endpoint, Channel, Connection, TransactionContract, CompatibilityFinding。全レコードに安定ID、snapshot/profile、原文anchor、review stateを持たせる。候補と承認、仕様意図とRTL抽出事実、検証計画と実行証跡を分離する。

## 2. 接続モデル
definitionとinstanceを分離。endpointはrole、direction、width/signedness、slice、clock/reset/power domain、protocol/version/profile、source anchor。channelは信号群、handshake、payload、ID、ordering、outstanding、response/error、latency、backpressure。接続はsource/destination instance endpoint、slice mapping、adapter、fanout、tie-off、未接続理由。幅変換、endianness変換、CDC、protocol bridgeは明示した変換契約を要求。
## 3. 契約照合
producer guaranteeとconsumer assumptionを方向別に比較。VALID保持、READY依存、payload安定、受付条件、response対応、順序、最大outstanding、reset中/解除直後、timeout、errorを確認。片側の規約が未記述なら互換性unknown。幅一致のみで互換としない。組合せloopやdeadlockは候補診断とし、構造/形式証跡なしで確定しない。
## 4. GUI
左にIP階層とポート一覧、中央に選択した接続のproducer/consumer仕様を左右比較。右側切替で実RTL instance接続、interface/modport、SVA、UVM agent。信号行選択で両端のsliceを強調。接続全体は既存回路図ツール連携、左→右、直交配線、階層維持。未接続/幅不一致/規約不一致/未判定を別表示。大規模SoCでは選択経路のみ展開。
## 5. 例
仮のready/validチャネルでproducerはstall中payload保持、consumerはreadyを任意に停止可能と定義。受理は同edge valid&&ready。producerがvalid提示のみでtransactionを完了する記述は競合候補。32bit→64bit接続は明示packing/byte enable/順序契約なしに自動承認しない。
## 6. 受入
IF-AT-01 同名別instanceを区別。02 slice欠落/重複。03 width adapterの根拠。04 handshake不一致。05 reset/domain不一致。06 未定義規約をunknown。07 接続両端から原文/RTL/SVAへ移動。08 profile変更で再評価。

## 7. 詳細実装契約 v0.22（後続拡張案）
### 7.1 データ型
InterfaceDefinition {protocolRef,version,roles,channelRefs}; Channel {payloadRefs,acceptPredicate,stabilityRule,idScope,orderingRef,outstandingLimit,errorPolicy}; Endpoint {instanceRef,portRef,direction,typeRef,domainRefs,role}; Binding {producerRef,consumerRef,bitMappings,adapterRef,tieOff,unconnectedReason}; Clause {kind:assumption/guarantee,predicateRef,eventRef,sourceAnchors}。
共通ID、snapshot/profile、instance、原文anchorは89/19に従う。
### 7.2 解析規則
89のendpoint/sliceを使用。方向・幅・bit対応・domain検査。幅変換は契約必須。producer保証がconsumer仮定を満たすか同一profile・時点で照合し対応式は91で反例探索。片側未記述はunknown。comb loopは構造候補、deadlock証明は別。
Coreで判定しUIで重複実装しない。根拠不足はunknown。
### 7.3 組合せ探索
valid/ready、payload変化、reset、ID、request提示×stall、accept×次request、response×reset、複数channel順序。受付、安定、完了、errorを個別期待。
33〜35に登録、09の義務へ対応付ける。未探索と対象外を区別。
### 7.4 GUI・連携
接続一覧から両端仕様/RTL/SVA比較。元階層回路図の配置を維持。
20の版固定APIと共通Viewerを使用。正式型/APIは別レビュー。
### 7.5 受入（仮fixture、未実行）
- IF-D01: 仮RV規約 valid=1,ready=0は未受理。
- IF-D02: stall中payload変化不一致。
- IF-D03: 32→64変換規約欠落。
- IF-D04: 同名別instance分離。
- IF-D05: domain不明は互換unknown。
