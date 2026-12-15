# 同期FIFO機能仕様（MVP評価用・設計案）

本仕様はAEL--Semiconductorのトレース・ビューワーを検証するためのサンプルであり、実製品仕様ではない。既存05/11にある動作を具体化する。RTL、SVA、実行証跡は未作成。

## 1. 構成とサイクル

単一クロック、同期active-low reset、非fall-through。初期構成 WIDTH=32、DEPTH=8。DEPTH>=1、WIDTH>=1を拡張候補とし、MVP default profileで保証するのは32×8のみ。アドレス幅はmax(1, ceil(log2(DEPTH)))、occupancy幅はmax(1, ceil(log2(DEPTH+1)))。
立上がりedge E[n] の直前の安定値を pre[n]、同じedgeでの受付判定を sample[n]、NBA更新後を post[n] と定義。readデータはread受理したE[n]のpost[n]に登録し、rd_valid=1とする。次の立上がりE[n+1]で外部が観測する登録応答である（11の「登録応答」をこのように明確化）。read response側のbackpressureはない。

## 2. インターフェース
|Signal|Direction|Width|意味|
|---|---|---:|---|
|clk|input|1|単一クロック|
|rst_n|input|1|同期reset、Lowで有効|
|wr_en|input|1|書き込み要求|
|wr_data|input|WIDTH|書き込みデータ|
|rd_en|input|1|読み出し要求|
|full|output|1|occupancy=DEPTH|
|empty|output|1|occupancy=0|
|wr_accept|output|1|当edgeのwrite受付条件|
|rd_accept|output|1|当edgeのread受付条件|
|rd_valid|output|1|登録read応答の有効|
|rd_data|output|WIDTH|登録read応答データ|

clk/rst_n/要求/データはサンプル時点で安定し、MVPは既知0/1とする。X/Z入力の扱いはTBD。full/emptyはoccupancyの比較から出力する。resetアサートから最初のedgeまで、既存状態を保持するがwr_accept/rd_acceptはrst_nで即時抑止する。

## 3. 書き込み・読み出し

<!-- REQ-FIFO-001 -->
### REQ-FIFO-001 データ順序
受理されたwriteデータは、resetによる廃棄がない限り、受理されたreadに対してFIFO順で応答する。未受理writeはキューに追加しない。未受理readはキューから削除しない。

<!-- REQ-FIFO-002 -->
### REQ-FIFO-002 Empty時の読み出し
pre[n]でemptyの場合、rd_enが1でもreadを受理せず、read pointerを更新しない（reset edgeを除く）。

<!-- REQ-FIFO-003 -->
### REQ-FIFO-003 Full時の書き込み
pre[n]でfullの場合、wr_enが1でもwriteを受理しない。未受理writeではwrite pointerを更新せず、格納済みmemoryに書き込まない（reset edgeを除く）。同一edgeでreadが受理される場合は、そのreadに伴うoccupancy減少を許容する。

<!-- REQ-FIFO-004 -->
### REQ-FIFO-004 Occupancy更新
reset解除中、occupancyの次値は現値 + write受理数 - read受理数。どちらも1または0。中間occupancyで両方受理の場合は不変。常に0..DEPTHを維持する。

<!-- REQ-FIFO-007 -->
### REQ-FIFO-007 同時要求・受付条件
rst_n=1時、wr_accept = wr_en && !full、rd_accept = rd_en && !empty。受付はpre[n]のfull/emptyを用いる。同じedgeでの空き発生やwrite到着によるbypassを行わない。
|pre occupancy|wr_en|rd_en|wr_accept|rd_accept|post occupancy|
|---|---:|---:|---:|---:|---|
|0|0|0|0|0|0|
|0|0|1|0|0|0|
|0|1|0|1|0|1|
|0|1|1|1|0|1|
|1..DEPTH-1|0|0|0|0|unchanged|
|1..DEPTH-1|0|1|0|1|pre-1|
|1..DEPTH-1|1|0|1|0|pre+1|
|1..DEPTH-1|1|1|1|1|unchanged|
|DEPTH|0|0|0|0|DEPTH|
|DEPTH|0|1|0|1|DEPTH-1|
|DEPTH|1|0|0|0|DEPTH|
|DEPTH|1|1|0|1|DEPTH-1|

<!-- REQ-FIFO-006 -->
### REQ-FIFO-006 Pointer wrap
受理時に対応pointerを1増加し、DEPTH-1から0へwrapする。未受理時は保持する（resetを除く）。memoryの範囲外にアクセスしない。

<!-- REQ-FIFO-008 -->
### REQ-FIFO-008 Read応答
受理されたreadに対して同じedgeのpost[n]でrd_valid=1、rd_dataにpre[n]のキュー先頭を登録。read非受理時はpost[n]でrd_valid=0、rd_dataは保持（resetを除く）。データ値の正しさはrd_valid=1時のみ外部契約として要求する。

## 4. Reset

<!-- REQ-FIFO-005 -->
### REQ-FIFO-005 Reset動作
rst_n=0のedgeでoccupancy、read/write pointer、rd_valid、rd_dataを0へ初期化する。memoryの物理内容をクリアする必要はなく、論理キューを空にする。reset中wr_accept/rd_accept=0。reset edge後empty=1、full=0。in-flightデータは廃棄し、reset解除後に旧データを有効応答しない。

## 5. 対象外と未定義
非同期クロック、read側backpressure、fall-through、full同時read/writeのwrite許容、empty同時read/writeのread許容、ECC、X/Z入力、DEPTH/WIDTHのdefault以外はMVP対象外またはTBD。仕様へ無断追加しない。
