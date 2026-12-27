# 41 FSM・状態遷移 v0.12

## 1. 範囲・優先度
P0。37〜40を補完する後続拡張。既存MVPの実装順序とschema v1は変更しない。

## 2. データ契約
型候補: State, Transition, Guard, Action。全レコードはstable ID、snapshot、profile、instance scope、原文anchor、承認状態を持つ。仕様意図・RTL抽出・検証計画・実行証跡は別レコード。未定義と0、対象外と未判定を区別する。

## 3. 機能要求
状態符号、初期状態、遷移条件、優先順位、保持、illegal state回復を明示。pre-stateとpost-stateを分離。条件重複・未定義・到達性を別診断。

## 4. 解析・組合せ探索
入力契約の型と参照を検査し、条件・動作・資源・時間の分割を33〜35の探索計画へ登録する。適用性、到達性、期待定義、検証義務、実行証跡を独立評価。未対応条件はunknown、根拠のない除外は禁止。変更時は10に従い依存する結果をstaleにする。

## 5. Workbench
状態×イベント表と遷移図、RTL case、SVAを同期選択。 共通左右比較を利用し、選択対象ID、原文位置、profile、snapshotを同期。欠落根拠は明示し、発光表現なし。診断から36のレビューへ移動できること。

## 6. API・連携
20のsnapshot付き読み取り契約を再利用。拡張型の正式schema、endpoint、CLIは実装前に契約レビューで確定。AIは候補のみ登録し、正本変更には承認を要求する。

## 7. 評価fixture・受入
IDLEでstartとreset同時成立時の優先未定義を検出。条件が成立しない場合の保持も独立確認。 評価用の仮仕様であり製品実行結果ではない。
- 41-AT-01: 正常条件と境界条件の期待を独立oracleで比較。
- 41-AT-02: 上記の不足・競合を故障注入で検出し、根拠を表示。
- 41-AT-03: 未定義・未判定・対象外を混同しない。
- 41-AT-04: GUIから原文とRTL/検証パタンへ双方向移動。
- 41-AT-05: profileまたはsnapshot変更後に旧証跡を現行合格としない。

## 8. 未決事項
具体的なschema/API、fixture実ファイル、性能予算、実装試験は未確定。P0は詳細化優先度でありMVPへの自動追加ではない。

## 9. 詳細実装契約 v0.22（後続拡張案）
### 9.1 データ型
Fsm {stateType,stateRefs,resetRule,illegalStatePolicy,transitionRefs}; State {encoding,label,invariants}; Transition {fromRef,toRef,guardRef,priority,priorityAnchors,actions,timing,sourceAnchors}。
共通ID、snapshot/profile、instance、原文anchorは89/19に従う。
### 9.2 解析規則
符号幅/重複、初期状態、参照を検査。pre状態ごとのguardを33/91へ渡し重複と穴を区別。優先根拠なしの同時成立を解決しない。保持は明示self-loopまたは規則。状態更新と出力/資源副作用は別期待。illegal encoding回復と到達性を分離。
Coreで判定しUIで重複実装しない。根拠不足はunknown。
### 9.3 組合せ探索
状態×イベント×reset×空き×error、start×abort/reset、終了×再開始、自己遷移。状態/出力/資源保持を個別確認。
33〜35に登録、09の義務へ対応付ける。未探索と対象外を区別。
### 9.4 GUI・連携
73の図/表/RTL case/if/SVA同期。配置変更で意味不変。
20の版固定APIと共通Viewerを使用。正式型/APIは別レビュー。
### 9.5 受入（仮fixture、未実行）
- FSM-D01: IDLE start×reset優先不足。
- FSM-D02: 保持未定義候補。
- FSM-D03: 重複符号拒否。
- FSM-D04: 到達不能と未判定を分離。
- FSM-D05: 自己遷移の副作用保持。
