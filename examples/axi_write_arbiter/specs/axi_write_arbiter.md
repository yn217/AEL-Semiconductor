# AXI系Write Arbiter 機能仕様（M3評価用ドラフト）

## 1. 対象
AXI4 writeの一部を模した評価fixture。2 initiator、1 target、32bit data、AW/W/B、INCR burstのみ、1 transaction outstandingを評価対象とする。AXI4全規格準拠を主張しない。read、exclusive、interconnectの全機能、early W buffering、IDの並行outstanding、アドレス変換は対象外。
各initiatorはVALIDをREADYに依存して立てない、stall中payloadを保持、正しいLEN/LASTを送る等の環境契約。AXI規格の版と詳細は実装時に原典と照合する。同期active-low reset、単一clock。

## 2. データパスと状態
AW選択器、AW pending payload register、owner register、W beat counter、B routing、round-robin pointer。状態 IDLE / AW_PENDING / WRITE / RESP。
各edgeのpreでhandshake=VALID&&READY、postで状態更新。AW受理とtargetへのAW送信を分離する。AW input受理後、targetへ登録payloadを提示。target AW受理後にWを通す。最後のW受理後にBを通す。Bがownerへ受理されたedgeでtransaction完了し、次edge以降に新AWを受付。

## 3. 要求
### REQ-AWA-001 AW arbitration
IDLE時のみAW要求を選択し、2要求同時ならround-robin pointerで決定。選択した1入力だけAWREADYを許可。受理時にowner、AWID、AWADDR、AWLEN、その他対応payloadを保持しAW_PENDINGへ。未受理時にownerを確定しない。
### REQ-AWA-002 AW stall
AW_PENDING中はtarget AWVALID=1、保持payloadを提示。AWREADY=0の間にpayload/ownerを変化させない。target AW受理後WRITEへ遷移。
### REQ-AWA-003 W routing
WRITE中はownerのWVALID/WDATA/WSTRB/WLASTをtargetへ接続し、target WREADYをownerのみに返す。非ownerはWREADY=0。AW未送信時およびRESP/IDLE中はWを受理しない。early Wが提示されても保持を環境に要求し、取り落とさない。
### REQ-AWA-004 Beat管理
AWLEN+1回のW受理を期待。beat counterはW handshake時のみ進行。WLAST提示だけでは解放しない。合法環境の最終beatが受理されたらRESPへ遷移。LEN/LAST不一致は環境違反として診断候補、回復仕様はTBD。
### REQ-AWA-005 B routing
RESP中、targetのBVALID/BRESP/BIDをownerへ転送し、owner BREADYをtargetへ返す。BIDは保存AWIDと一致する環境仮定。B stall中owner保持。B受理後にownerを解放しIDLEへ。W完了だけでは次AWを受付しない。
### REQ-AWA-006 Fairness
transaction完了時にround-robin pointerを完了ownerの次へ更新する。2 initiatorが継続要求し、各transactionが有限時間で完了する仮定の下で、連続して同一initiatorだけを選択しない。絶対cycle待ち上限はtarget/initiator stallが無制限のため規定しない。
### REQ-AWA-007 Reset
reset edgeで状態IDLE、owner valid=0、counter=0、pointer=0、pending AW無効。reset中handshakeを抑止。未完了transactionは両側環境と協調して廃棄する。片側resetのみは対象外。

## 4. 最低検証パタン
|ID|条件|期待|
|---|---|---|
|VP-AWA-01|両AW同時、空状態|1入力だけ受理、pointerに従う|
|VP-AWA-02|AW target stall、他AW到着|AW payload/owner保持|
|VP-AWA-03|W先行提示、AW未送信|W受理なし、AW送信後受理可能|
|VP-AWA-04|W stall中に他initiator W提示|owner以外へREADYなし|
|VP-AWA-05|WLAST=1、WREADY=0|状態/owner/counter保持|
|VP-AWA-06|最終W受理、B stall|RESP保持、次AW拒否|
|VP-AWA-07|B受理→次transaction|正しい応答宛先、交互選択|
|VP-AWA-08|AW_PENDING/WRITE/RESPでreset|協調廃棄、初期状態|
|VP-AWA-09|1beat/複数beat/最大LEN（合法範囲）|受理数、LAST一致|
|VP-AWA-10|不正LAST/BID|環境違反を検出、成功扱い禁止|
oracleはtransaction owner、AW payload、受理beat数、B宛先を独立ledgerで管理する。状態名や内部レジスタ実装に依存せず、外部handshakeと時点を基準にする。
