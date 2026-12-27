# 50 アドレス空間・メモリマップ v0.12

## 1. 範囲・優先度
P1。37〜40を補完する後続拡張。既存MVPの実装順序とschema v1は変更しない。

## 2. データ契約
型候補: AddressSpace, Region, Translation, Permission。全レコードはstable ID、snapshot、profile、instance scope、原文anchor、承認状態を持つ。仕様意図・RTL抽出・検証計画・実行証跡は別レコード。未定義と0、対象外と未判定を区別する。

## 3. 機能要求
byte/word単位、base/size、alias、remap、権限、decode優先、境界跨ぎ、非法応答を記述。任意精度整数で区間判定。

## 4. 解析・組合せ探索
入力契約の型と参照を検査し、条件・動作・資源・時間の分割を33〜35の探索計画へ登録する。適用性、到達性、期待定義、検証義務、実行証跡を独立評価。未対応条件はunknown、根拠のない除外は禁止。変更時は10に従い依存する結果をstaleにする。

## 5. Workbench
領域表、重複表示、decode RTL、アクセス検証を比較。 共通左右比較を利用し、選択対象ID、原文位置、profile、snapshotを同期。欠落根拠は明示し、発光表現なし。診断から36のレビューへ移動できること。

## 6. API・連携
20のsnapshot付き読み取り契約を再利用。拡張型の正式schema、endpoint、CLIは実装前に契約レビューで確定。AIは候補のみ登録し、正本変更には承認を要求する。

## 7. 評価fixture・受入
隣接半開区間は重複なし、明示aliasと意図しない重複を区別。 評価用の仮仕様であり製品実行結果ではない。
- 50-AT-01: 正常条件と境界条件の期待を独立oracleで比較。
- 50-AT-02: 上記の不足・競合を故障注入で検出し、根拠を表示。
- 50-AT-03: 未定義・未判定・対象外を混同しない。
- 50-AT-04: GUIから原文とRTL/検証パタンへ双方向移動。
- 50-AT-05: profileまたはsnapshot変更後に旧証跡を現行合格としない。

## 8. 未決事項
具体的なschema/API、fixture実ファイル、性能予算、実装試験は未確定。P0は詳細化優先度でありMVPへの自動追加ではない。

## 9. 詳細実装契約 v0.22（後続拡張案）
### 9.1 データ型
AddressSpace {addressBits,unit,regionRefs}; Region {base,size,targetRef,permissions,decodeCondition,priority,aliasRef,translationRef}; Translation {kind,sourceSpaceRef,targetSpaceRef,offset,mappingRef}; Access {address,lengthBytes,operation,privilege,securityContext,burstKind}。
共通ID、snapshot/profile、instance、原文anchorは89/19に従う。
### 9.2 解析規則
byte正規化後の半開区間[base,base+size)で比較。size>0、上限<=2^addressBits（byte addressの場合）。任意精度でoverflow検査。重複=max(start)<min(end)、隣接は非重複。alias/remapは根拠・mode・decode優先を照合。アクセス全byteまたは規定burst address列を検査。decode miss/権限違反/跨ぎの応答と副作用を別判定。
Coreで判定しUIで重複実装しない。根拠不足はunknown。
### 9.3 組合せ探索
base-1/base/end-1/end、aligned/misaligned、権限、remap、burst跨ぎ、alias、reset。
33〜35に登録、09の義務へ対応付ける。未探索と対象外を区別。
### 9.4 GUI・連携
区間表・重複箇所・アクセス行からdecode RTL/エラー仕様へ。
20の版固定APIと共通Viewerを使用。正式型/APIは別レビュー。
### 9.5 受入（仮fixture、未実行）
- ADDR-D01: [0x1000,0x1100)と[0x1100,0x1200)非重複。
- ADDR-D02: [0x1000,0x1100)と[0x1080,0x1180)重複。
- ADDR-D03: 0x10ffの2byteアクセス跨ぎ。
- ADDR-D04: 明示alias別分類。
- ADDR-D05: アドレス上限overflow。
