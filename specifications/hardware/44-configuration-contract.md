# 44 Parameter・Configuration v0.12

## 1. 範囲・優先度
P0。37〜40を補完する後続拡張。既存MVPの実装順序とschema v1は変更しない。

## 2. データ契約
型候補: Parameter, Profile, Constraint, Variant。全レコードはstable ID、snapshot、profile、instance scope、原文anchor、承認状態を持つ。仕様意図・RTL抽出・検証計画・実行証跡は別レコード。未定義と0、対象外と未判定を区別する。

## 3. 機能要求
型、合法範囲、依存式、default、override、generate条件、構成ごとの幅を記述。構成空間と評価済み集合を分離。

## 4. 解析・組合せ探索
入力契約の型と参照を検査し、条件・動作・資源・時間の分割を33〜35の探索計画へ登録する。適用性、到達性、期待定義、検証義務、実行証跡を独立評価。未対応条件はunknown、根拠のない除外は禁止。変更時は10に従い依存する結果をstaleにする。

## 5. Workbench
構成差分と階層・仕様・RTL・検証義務の変化を比較。 共通左右比較を利用し、選択対象ID、原文位置、profile、snapshotを同期。欠落根拠は明示し、発光表現なし。診断から36のレビューへ移動できること。

## 6. API・連携
20のsnapshot付き読み取り契約を再利用。拡張型の正式schema、endpoint、CLIは実装前に契約レビューで確定。AIは候補のみ登録し、正本変更には承認を要求する。

## 7. 評価fixture・受入
DEPTH=1/非2冪/最大値、非法値、未検証profileを区別。 評価用の仮仕様であり製品実行結果ではない。
- 44-AT-01: 正常条件と境界条件の期待を独立oracleで比較。
- 44-AT-02: 上記の不足・競合を故障注入で検出し、根拠を表示。
- 44-AT-03: 未定義・未判定・対象外を混同しない。
- 44-AT-04: GUIから原文とRTL/検証パタンへ双方向移動。
- 44-AT-05: profileまたはsnapshot変更後に旧証跡を現行合格としない。

## 8. 未決事項
具体的なschema/API、fixture実ファイル、性能予算、実装試験は未確定。P0は詳細化優先度でありMVPへの自動追加ではない。

## 9. 詳細実装契約 v0.22（後続拡張案）
### 9.1 データ型
Parameter {typeRef,legalDomain,defaultValue,dependencyRefs,derivedExprRef,sourceAnchors}; VariantConstraint {predicateRef,reason}; Profile {parameterBindings,compileProfileRef,applicability,approvalRef}; VariantResult {legalStatus,elaborationRef,obligationRefs,evidenceRefs}。
共通ID、snapshot/profile、instance、原文anchorは89/19に従う。
### 9.2 解析規則
依存graphをtopological sort、循環診断。default/overrideの出所を保持。型/合法域/制約を検査しunknownを非法にしない。幅は12/90。全構成空間と選定profileを分離、無限/未知分母は率なし。generate差は92のactive instanceで確認。
Coreで判定しUIで重複実装しない。根拠不足はunknown。
### 9.3 組合せ探索
min/max/default、非2冪、依存parameter、enable/disable、非法組合せ、同一定義異instance。
33〜35に登録、09の義務へ対応付ける。未探索と対象外を区別。
### 9.4 GUI・連携
profile差分のparameter、幅、instance、適用要求、義務/証跡。
20の版固定APIと共通Viewerを使用。正式型/APIは別レビュー。
### 9.5 受入（仮fixture、未実行）
- CFG-D01: 仮DEPTH=1 pointer幅1。
- CFG-D02: DEPTH=3 pointer幅2。
- CFG-D03: 仮合法域>=1で0非法。
- CFG-D04: 合法未検証profileは未実施。
- CFG-D05: 依存式循環診断。
