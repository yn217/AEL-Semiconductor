# 評価SoC bridge境界の仮定 (REM-051 / docs/99 8.1 具体化・レビュー前ドラフト)

状態: 契約レビュー前。各IP仕様(examples/*/specs/*.md)に書かれた事実と、本書が置く「仮定(ASSUME)」を分ける。仕様に無い値は確定値にせずOPENとする。RTLから値を補完しない。IP規範は変更しない。MVPには統合SoCを要求しない。

## 1. IP側が仕様で定めている事実
|IP|幅・容量|順序|reset|credit/flow|
|---|---|---|---|---|
|axi_write_arbiter|data 32bit、INCR、1 outstanding。AWADDR/AWID/AWLEN幅は仕様未記載|AW受理→target AW→W(owner)→B。完了までAW再受付なし|同期active-low、単一clock、協調廃棄|VALID/READY。stall中payload保持|
|async_fifo|WIDTH既定32、DEPTH既定8(2冪, >=4)|受理順=応答順、読出は登録応答|共通非同期assert、各domain同期deassert。w_ready/r_ready確認後にtraffic|full/emptyは保守的(同期遅延を許容)|
|noc_credit|flit 64bit、2 input x 2 VC、1 output|同一VC内packet順を環境が保証、head/body/tail/single、packet lock|同期reset、協調reset時credit=C(=4)|VC毎credit、return最大1/clk/VC、pre credit=0のreturnは次edge以降|
|l2_mshr|64byte line、4 MSHR、2 bank、entry毎最大2 waiter|waiter FIFO順に応答。同一line重複entryなし|同期reset、環境が未完了memory/refillを協調廃棄|backpressure(request stall)。read miss/refillのみ|
|sync_fifo|examples/sync_fifo/specs/fifo.md|FIFO順|同期|full/empty|

## 2. bridge境界(提案: top=sael_eval_soc)
直結しない。各境界に明示bridgeを置く。

|ID|境界|種別|内容|
|---|---|---|---|
|BR-AXI-NOC|u_arb target側 -> u_noc input|ASSUME|1 AXI write transactionを1 NoC packetに変換。AW情報をheadへ、W beatをbody/tailへ。1 outstandingのため順序は自明。VCは起点initiator毎に固定(u_host=VC0, u_dma=VC1)。bridgeはpre credit>0のVCにのみ送出|
|BR-WIDTH|AXI 32bit data <-> 64bit flit|OPEN|beat1個/flitか2beat詰めかは未決。AWADDR/AWID/AWLEN幅も未決。幅が確定するまで幅一致を合格としない(SOCFX-D03対象)|
|BR-CDC-REQ|u_noc/bridge <-> u_cdc_req(async_fifo)|ASSUME|FIFO WIDTHを64へ上書き(仕様既定32からの変更は評価案)。DEPTH=8。受理はlocal full/emptyのみで判断。FIFO内のflit順=packet順。FIFO容量とNoC credit(C=4)は別資源として二重に数え、credit不足でFIFOへ積んで回避しない|
|BR-CDC-RESP|L2応答/credit return <-> u_cdc_resp|ASSUME|response・credit returnをwrite domainへ戻す。credit return最大1/clk/VC(受信domainでは連続sampleにより束ねられうるため、return件数を欠落・重複させない符号化が必要)。符号化はOPEN|
|BR-NOC-L2|u_noc output -> u_l2 request|OPEN|NoCは64bit flit、L2は64byte lineのread miss/refillのみ。flitからline address/request IDを得る写像は未定義。request IDはin-flight内一意を環境が保証する前提|
|BR-L2-WRITE|AXI **write** <-> L2 **read miss**のみ|矛盾(要レビュー)|l2_mshr仕様はwriteback・write要求を対象外とする。AXI write経路をL2へ流す要求は現仕様で満たせない。解消案は(a)L2側に別read用initiatorを置きwrite経路はNoC出口で終端、(b)L2仕様拡張。未承認のため採用しない|

## 3. reset境界の仮定
- 共通外部reset assertで全IP・bridgeを同時に初期化し、未完了transaction/flit/refillは協調廃棄。片側のみのresetは対象外(各IP仕様と同じ)。
- 解除順序(ASSUME): u_noc(credit=C)、u_l2、u_cdc_req/u_cdc_resp(w_ready && r_ready)が全て解除完了してから、u_arbがAWを受理する。この順序が崩れる故障をreset順序不足mutationとして単独注入する。
- reset後に旧packet/旧refill応答が新entryへ対応しないこと。clock停止中のdeassert完了は保証しない。

## 4. credit・順序の境界仮定
- credit単位はflit。VC毎C=4。bridge/CDCのバッファはcreditに数えない(下流NoC出力先bufferのみ)。
- credit漏れ(returnの欠落/二重)とpacket順序違反(同一VC内の入れ替わり、同ID順序)は別の故障として別々に検出する(SOCFX-D05)。
- 異VCのreturnを混同しない。credit=Cでの余剰returnは環境違反として記録し飽和で隠さない。

## 5. 未決事項
BR-WIDTH、BR-CDC-RESPの符号化、BR-NOC-L2の写像、BR-L2-WRITEの矛盾。docs/99 8.1は「信号幅・ID変換・clock/reset・credit単位・アドレス範囲は個別fixture採用規約から確定」としており、docs/ は本書では変更しない。clock周期・domain割当もOPEN。
