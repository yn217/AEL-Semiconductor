# 53 Chiplet・Die間接続 v0.12

## 1. 範囲・優先度
P2。37〜40を補完する後続拡張。既存MVPの実装順序とschema v1は変更しない。

## 2. データ契約
型候補: Die, Link, Lane, TrainingState。全レコードはstable ID、snapshot、profile、instance scope、原文anchor、承認状態を持つ。仕様意図・RTL抽出・検証計画・実行証跡は別レコード。未定義と0、対象外と未判定を区別する。

## 3. 機能要求
die境界、link幅、clock、training、retry、credit、error、lane劣化、reset、電源依存を記述。物理測定は外部証跡。

## 4. 解析・組合せ探索
入力契約の型と参照を検査し、条件・動作・資源・時間の分割を33〜35の探索計画へ登録する。適用性、到達性、期待定義、検証義務、実行証跡を独立評価。未対応条件はunknown、根拠のない除外は禁止。変更時は10に従い依存する結果をstaleにする。

## 5. Workbench
die階層、link状態表、両端契約、検証ログを比較。 共通左右比較を利用し、選択対象ID、原文位置、profile、snapshotを同期。欠落根拠は明示し、発光表現なし。診断から36のレビューへ移動できること。

## 6. API・連携
20のsnapshot付き読み取り契約を再利用。拡張型の正式schema、endpoint、CLIは実装前に契約レビューで確定。AIは候補のみ登録し、正本変更には承認を要求する。

## 7. 評価fixture・受入
片側reset中のin-flight処理と再training後の受付条件を検査。 評価用の仮仕様であり製品実行結果ではない。
- 53-AT-01: 正常条件と境界条件の期待を独立oracleで比較。
- 53-AT-02: 上記の不足・競合を故障注入で検出し、根拠を表示。
- 53-AT-03: 未定義・未判定・対象外を混同しない。
- 53-AT-04: GUIから原文とRTL/検証パタンへ双方向移動。
- 53-AT-05: profileまたはsnapshot変更後に旧証跡を現行合格としない。

## 8. 未決事項
具体的なschema/API、fixture実ファイル、性能予算、実装試験は未確定。P0は詳細化優先度でありMVPへの自動追加ではない。

## 9. 詳細実装契約 v0.22（後続拡張案）
### 9.1 データ型
Die {instanceRefs,domainRefs}; Link {endpoints,laneRefs,payloadFormat,clockRelation,creditContract,retryContract,trainingFsmRef}; Lane {width,status,repairMapping}; TrainingRule {state,trigger,next,acceptAllowed,recovery}。
共通ID、snapshot/profile、instance、原文anchorは89/19に従う。
### 9.2 解析規則
両端幅、lane mapping、format、training、credit単位を照合。link activeと受付許可を分離。片側reset、lane劣化、retry、再training時のin-flightとcredit再初期化を確認。BER/物理timingは外部測定。商用規格準拠を推測しない。
Coreで判定しUIで重複実装しない。根拠不足はunknown。
### 9.3 組合せ探索
training×要求、active×lane fault、retry×credit return、片側reset×in-flight、power down×wake、degraded幅。
33〜35に登録、09の義務へ対応付ける。未探索と対象外を区別。
### 9.4 GUI・連携
die階層、両端契約、link状態、lane表、ログ比較。
20の版固定APIと共通Viewerを使用。正式型/APIは別レビュー。
### 9.5 受入（仮fixture、未実行）
- D2D-D01: training中受付規則不足。
- D2D-D02: 片側reset in-flight未定義。
- D2D-D03: lane劣化mapping不一致。
- D2D-D04: credit単位差。
- D2D-D05: 再training後受付条件未確認。
