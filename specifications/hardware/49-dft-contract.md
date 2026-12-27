# 49 DFT・Scan・MBIST v0.12

## 1. 範囲・優先度
P2。37〜40を補完する後続拡張。既存MVPの実装順序とschema v1は変更しない。

## 2. データ契約
型候補: TestMode, ScanChain, MemoryTest, TestConstraint。全レコードはstable ID、snapshot、profile、instance scope、原文anchor、承認状態を持つ。仕様意図・RTL抽出・検証計画・実行証跡は別レコード。未定義と0、対象外と未判定を区別する。

## 3. 機能要求
functional/test mode、clock/reset切替、scan enable、MBIST対象、repair、結果通知、復帰条件を記述。ATPG結果は外部証跡。

## 4. 解析・組合せ探索
入力契約の型と参照を検査し、条件・動作・資源・時間の分割を33〜35の探索計画へ登録する。適用性、到達性、期待定義、検証義務、実行証跡を独立評価。未対応条件はunknown、根拠のない除外は禁止。変更時は10に従い依存する結果をstaleにする。

## 5. Workbench
mode表、接続、制約、テスト報告を比較。 共通左右比較を利用し、選択対象ID、原文位置、profile、snapshotを同期。欠落根拠は明示し、発光表現なし。診断から36のレビューへ移動できること。

## 6. API・連携
20のsnapshot付き読み取り契約を再利用。拡張型の正式schema、endpoint、CLIは実装前に契約レビューで確定。AIは候補のみ登録し、正本変更には承認を要求する。

## 7. 評価fixture・受入
test mode解除時の初期化不足と未試験memoryを検出。 評価用の仮仕様であり製品実行結果ではない。
- 49-AT-01: 正常条件と境界条件の期待を独立oracleで比較。
- 49-AT-02: 上記の不足・競合を故障注入で検出し、根拠を表示。
- 49-AT-03: 未定義・未判定・対象外を混同しない。
- 49-AT-04: GUIから原文とRTL/検証パタンへ双方向移動。
- 49-AT-05: profileまたはsnapshot変更後に旧証跡を現行合格としない。

## 8. 未決事項
具体的なschema/API、fixture実ファイル、性能予算、実装試験は未確定。P0は詳細化優先度でありMVPへの自動追加ではない。

## 9. 詳細実装契約 v0.22（後続拡張案）
### 9.1 データ型
TestMode {entryConditions,exitConditions,clockRefs,resetRules,scanEnableRule,allowedFunctionalOperations}; ScanChain {orderedElementRefs,clockDomainRef,modeRef}; MemoryTest {memoryRef,algorithmRef,coverageScope,startEvent,doneEvent,resultRule,repairPolicy}。
共通ID、snapshot/profile、instance、原文anchorは89/19に従う。
### 9.2 解析規則
functional/test mode排他とclock/reset切替を検査。scan shift/captureを別phase。対象memory一覧とMBIST割当を照合。開始、完了、FAIL、repair、復帰初期化を別期待。ATPG coverageを機能検証coverageと混同しない。
Coreで判定しUIで重複実装しない。根拠不足はunknown。
### 9.3 組合せ探索
mode entry/exit、scan enable×clock/reset、MBIST start×functional request、done×repair、FAIL×復帰。
33〜35に登録、09の義務へ対応付ける。未探索と対象外を区別。
### 9.4 GUI・連携
mode表、chain一覧、memory割当、外部DFT報告と原文比較。
20の版固定APIと共通Viewerを使用。正式型/APIは別レビュー。
### 9.5 受入（仮fixture、未実行）
- DFT-D01: 未割当memory検出。
- DFT-D02: test解除後初期化未定義。
- DFT-D03: shift/capture区別。
- DFT-D04: FAIL/未実行区別。
- DFT-D05: 旧ATPG構成不一致。
