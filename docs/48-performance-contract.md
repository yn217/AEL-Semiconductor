# 48 性能・帯域・Latency v0.12

## 1. 範囲・優先度
P1。37〜40を補完する後続拡張。既存MVPの実装順序とschema v1は変更しない。

## 2. データ契約
型候補: Metric, Workload, MeasurementWindow, Budget。全レコードはstable ID、snapshot、profile、instance scope、原文anchor、承認状態を持つ。仕様意図・RTL抽出・検証計画・実行証跡は別レコード。未定義と0、対象外と未判定を区別する。

## 3. 機能要求
受付/完了基準、単位、clock、負荷、分布、warmup、測定窓、平均/最大/percentileを明示。理論値と測定値を分離。

## 4. 解析・組合せ探索
入力契約の型と参照を検査し、条件・動作・資源・時間の分割を33〜35の探索計画へ登録する。適用性、到達性、期待定義、検証義務、実行証跡を独立評価。未対応条件はunknown、根拠のない除外は禁止。変更時は10に従い依存する結果をstaleにする。

## 5. Workbench
性能予算と実測、transaction timeline、ボトルネック候補を比較。 共通左右比較を利用し、選択対象ID、原文位置、profile、snapshotを同期。欠落根拠は明示し、発光表現なし。診断から36のレビューへ移動できること。

## 6. API・連携
20のsnapshot付き読み取り契約を再利用。拡張型の正式schema、endpoint、CLIは実装前に契約レビューで確定。AIは候補のみ登録し、正本変更には承認を要求する。

## 7. 評価fixture・受入
256bit×1GHzの理論32GB/sと50%受付時16GB/sを区別。 評価用の仮仕様であり製品実行結果ではない。
- 48-AT-01: 正常条件と境界条件の期待を独立oracleで比較。
- 48-AT-02: 上記の不足・競合を故障注入で検出し、根拠を表示。
- 48-AT-03: 未定義・未判定・対象外を混同しない。
- 48-AT-04: GUIから原文とRTL/検証パタンへ双方向移動。
- 48-AT-05: profileまたはsnapshot変更後に旧証跡を現行合格としない。

## 8. 未決事項
具体的なschema/API、fixture実ファイル、性能予算、実装試験は未確定。P0は詳細化優先度でありMVPへの自動追加ではない。

## 9. 詳細実装契約 v0.22（後続拡張案）
### 9.1 データ型
Metric {kind,unit,eventStart,eventEnd,aggregation,limit,comparison,scope}; Workload {trafficPattern,requestSize,concurrency,backpressure,profile}; MeasurementWindow {warmup,start,end,includeIncomplete,clockRef}; Measurement {metricRef,sampleCount,value,distribution,provenance}。
共通ID、snapshot/profile、instance、原文anchorは89/19に従う。
### 9.2 解析規則
帯域=受理済payload bit総数/実時間。byte/sは÷8、GBは10^9 byte。理論ピーク=幅×周波数×転送数/edge。latencyのrequest/accept/response基準を固定。percentile方式を記録し平均/最大と区別。測定窓の未完了処理は規約必須。異domain cycleは時刻換算が必要。
Coreで判定しUIで重複実装しない。根拠不足はunknown。
### 9.3 組合せ探索
負荷0/低/飽和、burst、stall、outstanding、構成、clock変更、warmup、mixed traffic。
33〜35に登録、09の義務へ対応付ける。未探索と対象外を区別。
### 9.4 GUI・連携
予算対実測、分布、transaction timeline、資源別stall候補。因果断定は証拠必須。
20の版固定APIと共通Viewerを使用。正式型/APIは別レビュー。
### 9.5 受入（仮fixture、未実行）
- PERF-D01: 256bit×1GHz×1=32GB/s理論。
- PERF-D02: 仮50%受理で16GB/s。
- PERF-D03: 最大要求を平均で代替しない。
- PERF-D04: 測定窓不明はunknown。
- PERF-D05: 異domain cycle直接加算拒否。
