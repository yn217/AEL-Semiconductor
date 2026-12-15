# NoC Credit・Packet Lock制御 機能仕様（M5評価用ドラフト）

## 1. 評価構成
2 input × 2 VC、1 output、flit幅64bit。output先の各VC buffer容量C=4。入力はhead/body/tailまたはsingle flit、VC固定、同一VCのpacket順序を環境が保証する。ルーティング先は1出力固定。1 flit/clockの送信、各VCにつきcredit return最大1/clock。単一clock、同期reset。
構造案: input_fifo、vc_arbiter、packet_owner、credit_counter、output_mux。評価対象はcreditとpacket lock。ネットワーク全体のrouting/deadlock freedomは対象外。

## 2. 転送契約
出力はvalid/ready形式、送信受理=out_valid && out_ready。creditは受理済み送信で消費、下流からのreturnで加算。送信候補はpre credit>0のVCのみ。pre credit=0の同edge returnはそのedgeに使用せず次edge以降に利用。
stall中のoutput valid/payload/VCを保持する。入力FIFO popは送信受理時のみ。出力候補を保持する間、他の選択に切り替えない。

## 3. 要求
### REQ-NOC-001 Credit初期化
協調reset edgeで各VCのcreditをCに初期化する。下流bufferも空、in-flight returnなしという環境契約。片側reset時のcredit再同期は対象外。
### REQ-NOC-002 Credit更新
VCごとのpost credit=pre credit - sent(vc) + returned(vc)。送信/返却とも0または1。正常環境で0..Cを維持。異VCの返却を混同しない。credit=0の送信不可、credit=Cで送信なしの返却は環境違反。違反時の回復はTBD、飽和でエラーを隠さない。
### REQ-NOC-003 Arbiter
packet ownerなし、pending outputなしの場合、headまたはsingleを先頭に持ちpre credit>0の入力VCをround-robin選択。複数候補時は1件のみ。body/tail単独は環境違反。選択候補はstall中保持する。
### REQ-NOC-004 Packet lock
headが受理されたedgeでowner=(input,VC)を確定し、以降そのpacketのbody/tailのみ送信。ownerのflit待ち、credit枯渇、out_ready=0中もowner保持。他packetをinterleaveしない。single受理は同edgeにpacket完了。
### REQ-NOC-005 解放
ownerのtailが送信受理されたedgeでowner解除。tail提示のみでは解除しない。round-robin pointerはtail/single受理で次候補へ更新。次packet選択は次edge以降。
### REQ-NOC-006 保持と順序
入力FIFO popとcredit減少は同じ送信受理に対応。stall中のout payload/VCは不変。各packet内flitの順序と欠落/重複なしを維持。resetで未完了packetは協調廃棄。
### REQ-NOC-007 進行性の仮定
各packetが有限長、ownerのflitが有限時間内に到着、必要creditが有限時間内に返却、out_readyが必要回数成立する仮定の下で、packetが完了可能。ownerが停止する場合に他packetが待つことを許容。ネットワーク全体の無デッドロック保証や固定cycle上限はしない。

## 4. Credit条件表（正常環境）
|pre credit|send|return|post|備考|
|---|---:|---:|---|---|
|0|0|0|0|送信不可|
|0|0|1|1|次edge使用可|
|1..C-1|1|0|pre-1|受理時のみ|
|1..C-1|0|1|pre+1|返却|
|1..C-1|1|1|pre|同時更新|
|C|1|0|C-1|受理|
|C|1|1|C|算術上の更新、到達性は環境ledgerに従う|
|C|0|1|-|環境違反|

## 5. 最低検証パタン
|ID|条件|期待|
|---|---|---|
|VP-NOC-01|resetと複数VC|credit=C、owner無効|
|VP-NOC-02|連続送信でcredit枯渇|0で抑止、負数なし|
|VP-NOC-03|credit0とreturn同edge|そのedge送信不可|
|VP-NOC-04|同VC send/return同時|credit不変|
|VP-NOC-05|VC0送信、VC1返却|別々更新|
|VP-NOC-06|2 input競合、head stall|選択保持、非選択popなし|
|VP-NOC-07|owner body待ち/credit枯渇|他packet interleaveなし|
|VP-NOC-08|tail valid、ready=0|owner保持、credit/pop不変|
|VP-NOC-09|tail受理→次packet|解放、round-robin更新|
|VP-NOC-10|single flit、複数要求|1送信で完了|
|VP-NOC-11|不正credit return|環境違反として記録|
oracleはVCごとの下流占有/未返却credit ledgerとpacket順序、handshake履歴を管理。進行性は仮定付きformal/解析と別の実行証跡で検討する。
