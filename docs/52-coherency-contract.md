# 52 Cache Coherency・Memory Ordering v0.12

## 1. 範囲・優先度
P1。37〜40を補完する後続拡張。既存MVPの実装順序とschema v1は変更しない。

## 2. データ契約
型候補: CoherenceState, Line, Ownership, OrderingRule。全レコードはstable ID、snapshot、profile、instance scope、原文anchor、承認状態を持つ。仕様意図・RTL抽出・検証計画・実行証跡は別レコード。未定義と0、対象外と未判定を区別する。

## 3. 機能要求
line粒度、状態、owner/sharer、snoop、dirty、transient、競合、barrierの観測規則を記述。protocol固有の規約を明示。

## 4. 解析・組合せ探索
入力契約の型と参照を検査し、条件・動作・資源・時間の分割を33〜35の探索計画へ登録する。適用性、到達性、期待定義、検証義務、実行証跡を独立評価。未対応条件はunknown、根拠のない除外は禁止。変更時は10に従い依存する結果をstaleにする。

## 5. Workbench
line別状態遷移、agent別transaction、litmus期待を比較。 共通左右比較を利用し、選択対象ID、原文位置、profile、snapshotを同期。欠落根拠は明示し、発光表現なし。診断から36のレビューへ移動できること。

## 6. API・連携
20のsnapshot付き読み取り契約を再利用。拡張型の正式schema、endpoint、CLIは実装前に契約レビューで確定。AIは候補のみ登録し、正本変更には承認を要求する。

## 7. 評価fixture・受入
同一lineの競合writeとeviction、barrier前後を独立検証。 評価用の仮仕様であり製品実行結果ではない。
- 52-AT-01: 正常条件と境界条件の期待を独立oracleで比較。
- 52-AT-02: 上記の不足・競合を故障注入で検出し、根拠を表示。
- 52-AT-03: 未定義・未判定・対象外を混同しない。
- 52-AT-04: GUIから原文とRTL/検証パタンへ双方向移動。
- 52-AT-05: profileまたはsnapshot変更後に旧証跡を現行合格としない。

## 8. 未決事項
具体的なschema/API、fixture実ファイル、性能予算、実装試験は未確定。P0は詳細化優先度でありMVPへの自動追加ではない。

## 9. 詳細実装契約 v0.22（後続拡張案）
### 9.1 データ型
CoherenceModel {protocolRef,lineBytes,agentRefs,stateRefs,invariants,transitions,orderingModelRef}; LineState {lineRef,agentRef,stateRef,owner,sharers,dirty,transientRefs}; CoherenceOperation {kind,lineRef,requesterRef,phase,permissionEffects,dataSourceRule}; Litmus {initialState,agentPrograms,allowedOutcomes,forbiddenOutcomes,assumptions}。
共通ID、snapshot/profile、instance、原文anchorは89/19に従う。
### 9.2 解析規則
protocol固有の状態/permission、owner/sharer、dirty、transient、snoop応答を定義。採用invariantを個別照合。line coherenceと複数lineのmemory orderingは別解析。barrierの種類/対象/観測順序を明示。未記述の許容結果をMESI等から無断補完しない。
Coreで判定しUIで重複実装しない。根拠不足はunknown。
### 9.3 組合せ探索
同line/別line、read/write/evict/refill/snoop、dirty/clean、transient、競合owner、barrier、agent reset。
33〜35に登録、09の義務へ対応付ける。未探索と対象外を区別。
### 9.4 GUI・連携
line別状態表、agent timeline、litmus結果と仕様/RTL。
20の版固定APIと共通Viewerを使用。正式型/APIは別レビュー。
### 9.5 受入（仮fixture、未実行）
- COH-D01: 仮単一write権限invariantの二重owner違反。
- COH-D02: eviction×snoop未定義。
- COH-D03: dirty data source未確認。
- COH-D04: barrier観測規約不足。
- COH-D05: 別lineを同line競合にしない。
