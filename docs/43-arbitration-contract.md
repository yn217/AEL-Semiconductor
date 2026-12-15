# 43 Arbitration・Scheduling v0.12

## 1. 範囲・優先度
P1。37〜40を補完する後続拡張。既存MVPの実装順序とschema v1は変更しない。

## 2. データ契約
型候補: Requester, Arbiter, GrantPolicy, Fairness。全レコードはstable ID、snapshot、profile、instance scope、原文anchor、承認状態を持つ。仕様意図・RTL抽出・検証計画・実行証跡は別レコード。未定義と0、対象外と未判定を区別する。

## 3. 機能要求
要求資格、優先順位、round robin更新時点、lock、backpressure、grant保持、飢餓条件を記述。公平性は環境仮定付き。

## 4. 解析・組合せ探索
入力契約の型と参照を検査し、条件・動作・資源・時間の分割を33〜35の探索計画へ登録する。適用性、到達性、期待定義、検証義務、実行証跡を独立評価。未対応条件はunknown、根拠のない除外は禁止。変更時は10に従い依存する結果をstaleにする。

## 5. Workbench
要求組合せ表、grant履歴、RTL優先式、検証パタンを比較。 共通左右比較を利用し、選択対象ID、原文位置、profile、snapshotを同期。欠落根拠は明示し、発光表現なし。診断から36のレビューへ移動できること。

## 6. API・連携
20のsnapshot付き読み取り契約を再利用。拡張型の正式schema、endpoint、CLIは実装前に契約レビューで確定。AIは候補のみ登録し、正本変更には承認を要求する。

## 7. 評価fixture・受入
3要求同時、stall中の新規要求、grant受理とpointer更新を区別。 評価用の仮仕様であり製品実行結果ではない。
- 43-AT-01: 正常条件と境界条件の期待を独立oracleで比較。
- 43-AT-02: 上記の不足・競合を故障注入で検出し、根拠を表示。
- 43-AT-03: 未定義・未判定・対象外を混同しない。
- 43-AT-04: GUIから原文とRTL/検証パタンへ双方向移動。
- 43-AT-05: profileまたはsnapshot変更後に旧証跡を現行合格としない。

## 8. 未決事項
具体的なschema/API、fixture実ファイル、性能予算、実装試験は未確定。P0は詳細化優先度でありMVPへの自動追加ではない。

## 9. 詳細実装契約 v0.22（後続拡張案）
### 9.1 データ型
Arbiter {requesterRefs,eligibilityRule,policy,grantRepresentation,grantEvent,acceptEvent,pointerUpdateEvent,lockRule,fairnessRef}; Fairness {bound,unit,assumptions,scope}; GrantRecord {requesterRef,presentEvent,acceptEvent,lockOwner,pointerPre,pointerPost}。
共通ID、snapshot/profile、instance、原文anchorは89/19に従う。
### 9.2 解析規則
eligible=request∧許可条件。grant提示と受理を区別。RR開始点、wrap、更新時点を明示。stall中grant保持の要否、lock開始/終了、owner消滅の処理を確認。公平性は継続要求と下流進捗等の仮定付き。有限実行のみで無限飢餓なしを保証しない。
Coreで判定しUIで重複実装しない。根拠不足はunknown。
### 9.3 組合せ探索
request bitmask、pointer、lock、ready、撤回、reset、grant提示×stall、最終beat受理×新要求、lock中error。
33〜35に登録、09の義務へ対応付ける。未探索と対象外を区別。
### 9.4 GUI・連携
requester条件表、grant/accept時系列、pointer更新式。
20の版固定APIと共通Viewerを使用。正式型/APIは別レビュー。
### 9.5 受入（仮fixture、未実行）
- ARB-D01: 3要求同時の選択根拠。
- ARB-D02: 仮受理時更新でstall中pointer保持。
- ARB-D03: 仮stall中owner保持。
- ARB-D04: lock解放境界。
- ARB-D05: 公平性仮定不足。
