# 31 複雑IPの評価fixture計画 v0.7

同期FIFO以降の評価対象。目的はWorkbenchの多対多リンク、階層、profile、CDC、複数チャネル、状態遷移の扱いを検証すること。商用IPの規範仕様ではない。MVPを遅らせないようM3/M5へ分離する。今回の各examplesの仕様はドラフトで、RTL・SVA・検証実績・構造化レコードは未作成。

|fixture|段階|設計規模案|検証するSAEL能力|
|---|---|---|---|
|sync_fifo|MVP|単一module・1domain|原文/コード/パタン精密範囲、候補、欠落|
|async_fifo|M3|2domain、同期器2方向|Gray、CDC、reset契約、異domain時点|
|axi_write_arbiter|M3|2 requester、AW/W/B、1 target|チャネル間依存、保持、ID/順序、同時条件|
|l2_mshr|M5|4 MSHR、2 bank、waiter|同一line合流、資源競合、分散実装|
|noc_credit|M5|2 input/2 VC、1 output|credit/packet lock、進行性、構成依存|

## 1. 共通成果物
各fixtureに specs/ の規範文書、RTL/SVA、パタン、構造化要求、構成、正解アンカー、参照モデル、実行結果を段階的に追加。仕様の未定義箇所はTBD。入力/状態/観測の時点を明示し、実装から期待値を逆算しない。正解範囲は独立レビュー。外部IPや既存設計の転用は別途確認。
検証パタンは本書に列挙した最低候補から具体化し、義務を09/24に従い登録。全要求が単一パタンで確認済みになるような粗い対応を禁止。

## 2. 評価ケースと比較
|ID|対象|操作|
|---|---|---|
|FX-01|async_fifo|仕様の同期器段数から2方向のinstance/構文、CDC証跡へ移動|
|FX-02|async_fifo|write側のfullとread側のemptyを別domainのタイミングで表示|
|FX-03|axi_write_arbiter|AW受付、W owner保持、WLAST受理、B応答の複数範囲へ移動|
|FX-04|axi_write_arbiter|READY低下中の保持条件と、対応SVA/checkpointを比較|
|FX-05|l2_mshr|同一line検索、allocation、merge、freeを複数moduleにまたがって表示|
|FX-06|l2_mshr|MSHR満杯でもmerge可の条件と、waiter満杯時拒否を区別|
|FX-07|noc_credit|credit decrement/incrementと同時更新を関連付け、異VCを混同しない|
|FX-08|noc_credit|packet lockとtail受理の解放条件、進行性の仮定を比較|
|FX-09|全|同じmodule名/信号名、異profile、異instanceで誤リンクしない|
|FX-10|全|変異・削除・重複・構成差・未実施結果を区別|

## 3. 機能的なoracleとトレースoracle
機能oracleは抽象キュー、scoreboard、transaction table、credit ledger等を個別作成。実RTLの内部式をそのままモデルにコピーしない。時点/環境仮定/到達不能条件を記録。トレースoracleは正しいartifact、範囲、role、適用profileと、無関係な紛らわしい範囲を保持。
テスト結果は実行した場合にだけ証跡登録。CDC安全性やNoC deadlock freedom等は単一のsimulationで保証しない。未実装fixtureを使ったAI精度の実測結果を報告しない。

## 4. 実装順序
同期FIFOでブラウザ比較のP0を成立させ、M3でasync_fifo・axi_write_arbiter、M5でl2_mshr・noc_creditへ進む。後続fixtureの仕様を先に準備することは可能だが、MVP受入の必須対象へ追加しない。
