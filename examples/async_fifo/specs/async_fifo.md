# 非同期FIFO 機能仕様（M3評価用ドラフト）

## 1. 前提・構成
デフォルトWIDTH=32、DEPTH=8（2の冪、DEPTH>=4のみ対応する評価案）。write/readの独立クロック。binary pointerはアドレス幅+1bit、Gray pointerを各方向へ2段同期。memoryはdual-port、writeはwclk、readはrclkで受理。読み出しは登録応答、fall-throughなし。実際のCDC signoffや物理制約は別証跡。
resetは共通の非同期assert、各domainで同期deassertする方式を仮採用。片側だけのresetや片側状態の保存は対象外。環境はresetを両側に伝達し、両側解除完了の通知を得てからtrafficを開始。停止中クロックでの解除完了を保証しない。clock停止中の安全性は別の検証対象。

## 2. インターフェース
|domain|信号|方向|幅|意味|
|---|---|---|---:|---|
|write|wclk|in|1|write clock|
|write|wr_en / wr_data|in|1 / WIDTH|write要求|
|write|full / wr_accept|out|1 / 1|ローカルfullと受付|
|write|w_ready|out|1|reset解除完了|
|read|rclk|in|1|read clock|
|read|rd_en|in|1|read要求|
|read|empty / rd_accept|out|1 / 1|ローカルemptyと受付|
|read|rd_valid / rd_data|out|1 / WIDTH|登録応答|
|read|r_ready|out|1|reset解除完了|
|common|arst_n|in|1|共通reset、active-low|

## 3. 要求
### REQ-AF-001 ローカル受付
write側はw_ready && wr_en && !full、read側はr_ready && rd_en && !emptyで当該domainのedgeに受理する。相手側の生pointerや要求を直接用いない。同期遅延で受付が保守的に抑制されることは許容する。
### REQ-AF-002 Pointer
受理時のみ自domainのbinary pointerを1増加し、2*DEPTH境界でwrap。未受理時は保持（reset除く）。memoryアドレスは下位bit。Grayはbinary値から b ^ (b >> 1) を生成し、送信側で登録。連続する受理pointer更新でGrayは1bitだけ変化する。受信domainの連続sampleは複数の送信更新を飛び越えるため、受信値の1bit変化は要求しない。
### REQ-AF-003 CDC
write Gray pointerをread clockで2段、read Gray pointerをwrite clockで2段同期。各bitの同期段構造、domain、resetを明示し、第1段からの直接機能使用を禁止。物理的なGray busのskew/max delay制約はEDAフローで別途定義/確認する。
### REQ-AF-004 Full/Empty
各domainはローカルpointerと第2段同期済み相手pointerに基づく状態を使用。emptyはread側が観測したwrite pointerとread pointerが等しい状態、fullはwrite側が観測したread pointerとの差がDEPTHの状態に相当する。実装で登録flagを採用する場合も、次の受付edgeまでにローカルpointer更新を反映し、overflow/underflowを防ぐ。相手側の進行によるflag解除は同期遅延を許容。厳密な解除サイクルは構造選定後に固定。
### REQ-AF-005 順序
受理writeは、resetによる廃棄がない限り、受理readにFIFO順で応答する。read受理edgeの更新後にrd_valid/dataを登録。未受理readでvalid=0、data保持。論理データ数を0..DEPTHに保つ。fullとemptyは異domainの観測値なので同時状態だけで異常と判断しない。
### REQ-AF-006 Reset
共通reset assertで両側pointer/同期段/有効状態を初期化し、論理データを廃棄。memory物理clear不要。各domainで同期deassertし、解除完了前の受付を抑止。traffic再開は両readyを環境が確認後。非同期reset解除によるRDC安全性は別解析。
### REQ-AF-007 クロック停止/再開
一方のclock停止中も他方のローカル受付規約を維持。資源不足で停止する場合は相手clock再開・同期反映後に回復可能。clock停止中の固定時間進行性を保証しない。

## 4. 検証パタン候補
|ID|条件|期待|
|---|---|---|
|VP-AF-01|write速/read遅、連続write|overflowなし、full抑止|
|VP-AF-02|read速/write遅、連続read|underflowなし、empty抑止|
|VP-AF-03|非整数clock比、位相差、pointer wrap|順序、送信Gray変化|
|VP-AF-04|read停止→満杯→再開|full保持、安全側回復|
|VP-AF-05|write停止→空→再開|empty保持、安全側回復|
|VP-AF-06|中間/満杯で共通reset、解除順差|旧データ廃棄、両ready前trafficなし|
|VP-AF-07|同期段数/第1段参照故障|構造検査で検出|
|VP-AF-08|Gray bus制約/CDC証跡の欠落|未確認と表示|
期待値は独立transaction queueと各domainの受理edgeを基準にする。同時edgeの処理は同じ事前キュー状態を用い、未受理writeをreadへ渡さない。実シミュレーション時の同時edge定義を明示する。Metastability安全性はsimulationのみで証明しない。
