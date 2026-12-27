# 45 割込み・例外処理 v0.12

## 1. 範囲・優先度
P1。37〜40を補完する後続拡張。既存MVPの実装順序とschema v1は変更しない。

## 2. データ契約
型候補: InterruptSource, Pending, Mask, Route。全レコードはstable ID、snapshot、profile、instance scope、原文anchor、承認状態を持つ。仕様意図・RTL抽出・検証計画・実行証跡は別レコード。未定義と0、対象外と未判定を区別する。

## 3. 機能要求
edge/level、pending保持、mask位置、優先順位、clear、再通知、同時発生、resetを明示。

## 4. 解析・組合せ探索
入力契約の型と参照を検査し、条件・動作・資源・時間の分割を33〜35の探索計画へ登録する。適用性、到達性、期待定義、検証義務、実行証跡を独立評価。未対応条件はunknown、根拠のない除外は禁止。変更時は10に従い依存する結果をstaleにする。

## 5. Workbench
発生源から通知先の経路、CSR、RTL、期待波形を比較。 共通左右比較を利用し、選択対象ID、原文位置、profile、snapshotを同期。欠落根拠は明示し、発光表現なし。診断から36のレビューへ移動できること。

## 6. API・連携
20のsnapshot付き読み取り契約を再利用。拡張型の正式schema、endpoint、CLIは実装前に契約レビューで確定。AIは候補のみ登録し、正本変更には承認を要求する。

## 7. 評価fixture・受入
mask中発生と解除、clearと再発生同時の期待不足を検出。 評価用の仮仕様であり製品実行結果ではない。
- 45-AT-01: 正常条件と境界条件の期待を独立oracleで比較。
- 45-AT-02: 上記の不足・競合を故障注入で検出し、根拠を表示。
- 45-AT-03: 未定義・未判定・対象外を混同しない。
- 45-AT-04: GUIから原文とRTL/検証パタンへ双方向移動。
- 45-AT-05: profileまたはsnapshot変更後に旧証跡を現行合格としない。

## 8. 未決事項
具体的なschema/API、fixture実ファイル、性能予算、実装試験は未確定。P0は詳細化優先度でありMVPへの自動追加ではない。

## 9. 詳細実装契約 v0.22（後続拡張案）
### 9.1 データ型
InterruptSource {triggerKind,polarity,domainRef,pendingRule,maskStage,clearRule,priorityRef,routeRefs}; Route {sourceRef,destinationRef,aggregationRule,domainCrossingRef}; ExceptionRule {cause,reportingEvent,recoveryAction,sideEffects,priority}。
共通ID、snapshot/profile、instance、原文anchorは89/19に従う。
### 9.2 解析規則
raw event/pending/mask/IRQ/ackを別観測。maskがpending生成か通知のみを抑止するか明示。edge/level再通知、clear×set、複数source優先、reset保持を検査。CSRは37、CDCは40と照合。
Coreで判定しUIで重複実装しない。根拠不足はunknown。
### 9.3 組合せ探索
event×mask、event×clear、unmask×pending、複数source、level継続、reset×発生。pending/IRQ/cause/他source保持を別期待。
33〜35に登録、09の義務へ対応付ける。未探索と対象外を区別。
### 9.4 GUI・連携
発生源→CSR→通知先、イベント表と原文/RTL/波形。
20の版固定APIと共通Viewerを使用。正式型/APIは別レビュー。
### 9.5 受入（仮fixture、未実行）
- IRQ-D01: 仮通知のみmask中 pending=1,IRQ=0。
- IRQ-D02: unmask後pendingならIRQ=1。
- IRQ-D03: clear×set優先不足。
- IRQ-D04: level再通知未定義。
- IRQ-D05: 他source pending保持。
