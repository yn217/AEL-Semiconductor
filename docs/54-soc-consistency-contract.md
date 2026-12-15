# 54 SoC全体の仕様整合性 v0.12

## 1. 範囲・優先度
P1。37〜40を補完する後続拡張。既存MVPの実装順序とschema v1は変更しない。

## 2. データ契約
型候補: IntegrationContract, Dependency, Finding。全レコードはstable ID、snapshot、profile、instance scope、原文anchor、承認状態を持つ。仕様意図・RTL抽出・検証計画・実行証跡は別レコード。未定義と0、対象外と未判定を区別する。

## 3. 機能要求
IP版、profile、接続、アドレス、clock/reset/power、性能予算、割込み経路の依存を統合。局所合格を全体合格としない。

## 4. 解析・組合せ探索
入力契約の型と参照を検査し、条件・動作・資源・時間の分割を33〜35の探索計画へ登録する。適用性、到達性、期待定義、検証義務、実行証跡を独立評価。未対応条件はunknown、根拠のない除外は禁止。変更時は10に従い依存する結果をstaleにする。

## 5. Workbench
階層別診断一覧から両IP原文・RTLへ移動。 共通左右比較を利用し、選択対象ID、原文位置、profile、snapshotを同期。欠落根拠は明示し、発光表現なし。診断から36のレビューへ移動できること。

## 6. API・連携
20のsnapshot付き読み取り契約を再利用。拡張型の正式schema、endpoint、CLIは実装前に契約レビューで確定。AIは候補のみ登録し、正本変更には承認を要求する。

## 7. 評価fixture・受入
IP単体で合法でも接続幅、reset順序、アドレス重複が矛盾するfixtureを検出。 評価用の仮仕様であり製品実行結果ではない。
- 54-AT-01: 正常条件と境界条件の期待を独立oracleで比較。
- 54-AT-02: 上記の不足・競合を故障注入で検出し、根拠を表示。
- 54-AT-03: 未定義・未判定・対象外を混同しない。
- 54-AT-04: GUIから原文とRTL/検証パタンへ双方向移動。
- 54-AT-05: profileまたはsnapshot変更後に旧証跡を現行合格としない。

## 8. 未決事項
具体的なschema/API、fixture実ファイル、性能予算、実装試験は未確定。P0は詳細化優先度でありMVPへの自動追加ではない。

## 9. 詳細実装契約 v0.22（後続拡張案）
### 9.1 データ型
IntegrationContract {topRef,ipBindings,connectionRefs,addressSpaceRefs,domainRefs,powerRefs,interruptRoutes,performanceBudgets,profileRef}; IpBinding {instanceRef,definitionRef,versionDigest,profileRef,contractRefs}; Finding {ruleId,affectedRefs,sourceAnchors,classification,dependencyRefs}。
共通ID、snapshot/profile、instance、原文anchorは89/19に従う。
### 9.2 解析規則
IP版/構成→階層→port/接続→address→clock/reset/power→interrupt→transaction/性能→証跡。37〜53の個別検査を利用し原因と派生影響を分離。未取得IPはpartial。接続両端契約とelaboration比較。変更依存closureで再評価。局所PASSをSoC PASSに昇格しない。
Coreで判定しUIで重複実装しない。根拠不足はunknown。
### 9.3 組合せ探索
複数IP同時動作、共有資源、reset/power境界、address重複、backpressure伝搬、IRQ競合、構成差。IP跨ぎ義務を個別生成。
33〜35に登録、09の義務へ対応付ける。未探索と対象外を区別。
### 9.4 GUI・連携
階層診断から両IP原文/RTL、元回路図の選択経路、影響範囲。
20の版固定APIと共通Viewerを使用。正式型/APIは別レビュー。
### 9.5 受入（仮fixture、未実行）
- SOC-D01: IP単体合法でも接続幅不一致。
- SOC-D02: address重複。
- SOC-D03: reset順序矛盾。
- SOC-D04: 未取得IPでpartial。
- SOC-D05: IP改版で依存証跡stale。
