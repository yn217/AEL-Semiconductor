# 42 メモリ・SRAM v0.12

## 1. 範囲・優先度
P0。37〜40を補完する後続拡張。既存MVPの実装順序とschema v1は変更しない。

## 2. データ契約
型候補: Memory, Port, Access, CollisionPolicy。全レコードはstable ID、snapshot、profile、instance scope、原文anchor、承認状態を持つ。仕様意図・RTL抽出・検証計画・実行証跡は別レコード。未定義と0、対象外と未判定を区別する。

## 3. 機能要求
depth、幅、bank、byte mask、read latency、同一アドレスread/write、write/write、初期化、未定義値を記述。ポート組合せを列挙。

## 4. 解析・組合せ探索
入力契約の型と参照を検査し、条件・動作・資源・時間の分割を33〜35の探索計画へ登録する。適用性、到達性、期待定義、検証義務、実行証跡を独立評価。未対応条件はunknown、根拠のない除外は禁止。変更時は10に従い依存する結果をstaleにする。

## 5. Workbench
アドレス・ポート表とサイクル期待値、RTL、macro仕様を比較。 共通左右比較を利用し、選択対象ID、原文位置、profile、snapshotを同期。欠落根拠は明示し、発光表現なし。診断から36のレビューへ移動できること。

## 6. API・連携
20のsnapshot付き読み取り契約を再利用。拡張型の正式schema、endpoint、CLIは実装前に契約レビューで確定。AIは候補のみ登録し、正本変更には承認を要求する。

## 7. 評価fixture・受入
同一アドレス同時read/writeのold/new/no-changeを区別。異アドレスとmask重複も検査。 評価用の仮仕様であり製品実行結果ではない。
- 42-AT-01: 正常条件と境界条件の期待を独立oracleで比較。
- 42-AT-02: 上記の不足・競合を故障注入で検出し、根拠を表示。
- 42-AT-03: 未定義・未判定・対象外を混同しない。
- 42-AT-04: GUIから原文とRTL/検証パタンへ双方向移動。
- 42-AT-05: profileまたはsnapshot変更後に旧証跡を現行合格としない。

## 8. 未決事項
具体的なschema/API、fixture実ファイル、性能予算、実装試験は未確定。P0は詳細化優先度でありMVPへの自動追加ではない。

## 9. 詳細実装契約 v0.22（後続拡張案）
### 9.1 データ型
Memory {depth,width,bankCount,addressMapping,initializationPolicy,portRefs}; MemoryPort {kind,domainRef,acceptRule,readLatency,writeMaskGranularity}; CollisionRule {portPair,operationPair,addressRelation,maskRelation,timingRelation,readResult,writeResult,priority,sourceAnchors}。readResult=old/new/no_change/undefined/unknown。
共通ID、snapshot/profile、instance、原文anchorは89/19に従う。
### 9.2 解析規則
address範囲/mask粒度検査、bank/row変換を明示。port組合せの同address、異address同bank、異bank、mask重複を分類。read latencyの受付/提示/受理時点を区別。old/new/no_changeのread応答とmemory更新を別判定。重複write優先不足を診断。異domain共通edge禁止。
Coreで判定しUIで重複実装しない。根拠不足はunknown。
### 9.3 組合せ探索
read/read、read/write、write/write、mask全部/一部/なし、初期化/reset、bank競合、端点address、ECC/scrub×write。
33〜35に登録、09の義務へ対応付ける。未探索と対象外を区別。
### 9.4 GUI・連携
port組合せとpre/post memory、read応答、macro仕様/RTLを比較。
20の版固定APIと共通Viewerを使用。正式型/APIは別レビュー。
### 9.5 受入（仮fixture、未実行）
- MEM-D01: 仮old-data old=0x12,new=0x34→read=0x12。
- MEM-D02: 仮new-data→read=0x34。
- MEM-D03: no-changeは前回出力保持。
- MEM-D04: 重複write優先不足。
- MEM-D05: 異domain衝突時点未定義。
