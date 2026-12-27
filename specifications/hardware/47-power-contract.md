# 47 電力ドメイン・低消費電力 v0.12

## 1. 範囲・優先度
P1。37〜40を補完する後続拡張。既存MVPの実装順序とschema v1は変更しない。

## 2. データ契約
型候補: PowerDomain, PowerState, Isolation, Retention。全レコードはstable ID、snapshot、profile、instance scope、原文anchor、承認状態を持つ。仕様意図・RTL抽出・検証計画・実行証跡は別レコード。未定義と0、対象外と未判定を区別する。

## 3. 機能要求
電源状態、合法遷移、isolation値、retention対象、save/restore、clock/reset順序、in-flight処理を明示。UPF証跡と機能意図を分離。

## 4. 解析・組合せ探索
入力契約の型と参照を検査し、条件・動作・資源・時間の分割を33〜35の探索計画へ登録する。適用性、到達性、期待定義、検証義務、実行証跡を独立評価。未対応条件はunknown、根拠のない除外は禁止。変更時は10に従い依存する結果をstaleにする。

## 5. Workbench
電源状態表、シーケンス、UPF、RTL、検証結果を比較。 共通左右比較を利用し、選択対象ID、原文位置、profile、snapshotを同期。欠落根拠は明示し、発光表現なし。診断から36のレビューへ移動できること。

## 6. API・連携
20のsnapshot付き読み取り契約を再利用。拡張型の正式schema、endpoint、CLIは実装前に契約レビューで確定。AIは候補のみ登録し、正本変更には承認を要求する。

## 7. 評価fixture・受入
電源遮断前isolation、復帰時restoreと受付開始の順序不足を検出。 評価用の仮仕様であり製品実行結果ではない。
- 47-AT-01: 正常条件と境界条件の期待を独立oracleで比較。
- 47-AT-02: 上記の不足・競合を故障注入で検出し、根拠を表示。
- 47-AT-03: 未定義・未判定・対象外を混同しない。
- 47-AT-04: GUIから原文とRTL/検証パタンへ双方向移動。
- 47-AT-05: profileまたはsnapshot変更後に旧証跡を現行合格としない。

## 8. 未決事項
具体的なschema/API、fixture実ファイル、性能予算、実装試験は未確定。P0は詳細化優先度でありMVPへの自動追加ではない。

## 9. 詳細実装契約 v0.22（後続拡張案）
### 9.1 データ型
PowerDomain {instanceRefs,supplyRefs,stateRefs,retentionRefs,isolationRefs}; PowerState {supplyStatus,clockPolicy,resetPolicy,allowedOperationRefs}; PowerTransition {from,to,steps,guards,timeoutPolicy}; Isolation {boundaryRef,clampValue,enableCondition}; Retention {targetRef,saveEvent,restoreEvent,validityRule}。
共通ID、snapshot/profile、instance、原文anchorは89/19に従う。
### 9.2 解析規則
採用仕様の部分順序からisolation、save、clock停止、power off、power good、restore、reset、受付再開の制約を抽出。矛盾する順序は循環として検出。未定義を一般的な電源制御順で埋めない。in-flight drain/abort/保持を個別期待。UPFとpower-aware実測は別証跡。
Coreで判定しUIで重複実装しない。根拠不足はunknown。
### 9.3 組合せ探索
on/off/retention/transition、要求×power down、wake×reset、save×write、restore×受付、isolation×境界出力。
33〜35に登録、09の義務へ対応付ける。未探索と対象外を区別。
### 9.4 GUI・連携
電源状態表と順序表、UPF/RTL/波形。domain色と文字併用。
20の版固定APIと共通Viewerを使用。正式型/APIは別レビュー。
### 9.5 受入（仮fixture、未実行）
- PWR-D01: 遮断前isolation根拠不足。
- PWR-D02: 仮restore前受付禁止の違反。
- PWR-D03: retained/non-retained分離。
- PWR-D04: in-flight処理TBD。
- PWR-D05: 旧UPF証跡stale。
