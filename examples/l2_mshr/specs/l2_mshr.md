# L2 MSHR制御 機能仕様（M5評価用ドラフト）

## 1. 評価構成
2 bank、4 MSHR（全bank共有）、各entryは最大2 waiter、64byte line、read miss/refillのみ。1 request受付/clock、1 refill応答/clock、1 requester response送信/clock。writeback、dirty eviction、coherence、ECC、partial refillは対象外。アドレスからline addressを求め、bankはline address下位1bit。実際のL2 Cache全体の仕様ではない。
構造案: req_ctrl、mshr_table、refill_ctrl、resp_ctrl。同一仕様が複数moduleにまたがることを評価する。同期reset、単一clock。refillデータはline単位で一括受理する仮定。

## 2. Entry状態
FREE / WAIT_REFILL / RESPOND。entryはlineAddr、bank、waiter IDs（FIFO順）、memory request送信済み状態、refill dataを保持。request IDはin-flight内一意と環境が保証。内部memory commandにはentry IDを付ける。各edgeはpre状態で判定しpost更新。

## 3. 要求
### REQ-MSHR-001 一意性
非FREE entry間で同一line addressを重複保持しない。bankだけの一致をline一致と見なさない。
### REQ-MSHR-002 新規割当
受理requestと同一lineの非FREE entryがなく、preでFREE entryがある場合にのみ新規割当。最低番号FREEを選択する評価案。WAIT_REFILL、最初のwaiter、送信未完状態を設定。FREEがなくhit mergeも不可ならrequest backpressure。
### REQ-MSHR-003 Merge
同一lineのWAIT_REFILL entryがありwaiterに空きがあればmerge。FREE entryの有無に依存しない。RESPOND entryにはmergeせず、該当line requestをstall。waiter満杯では他entryへの新規割当も禁止。
### REQ-MSHR-004 Memory command
各割当entryについて1回だけmemory requestを受理させる。未受理中は選択とpayloadを保持。複数候補はround-robin。受理済みentryを再送しない。refillはcommand受理済みWAIT_REFILL entryに対応し、未知entry/refill重複は環境違反として診断。
### REQ-MSHR-005 Refillと応答
refill受理で該当entryをRESPONDへ移行しdata保持。waiter順にresponse ID/dataを出力し、response READY=0の間は選択とpayload保持。最後のwaiter応答が受理されたedgeでFREEにする。RESPOND中entryは他lineへ再利用しない。
### REQ-MSHR-006 同時イベント
同一WAIT_REFILL entryへのmerge requestとrefill受理が同edgeなら、pre状態に従いwaiter空きがあればmergeを受理し、postのRESPOND waiter listに含める。最後のresponse受理と新規requestが同edgeでも、preでFREEでないentryはそのedgeの割当に使わない。同一line RESPONDへのrequestもそのedgeはstall。
### REQ-MSHR-007 Reset
reset edgeで全entry FREE、valid/送信/応答保持状態を無効化。環境は未完了memory request/refillを協調廃棄する。reset前応答がreset後の新entryに誤対応しないことを環境契約と合わせて確認。

## 4. 条件表
|pre 同一line|状態|waiter空き|FREEあり|request|
|---|---|---|---|---|
|なし|-|-|あり|新規割当|
|なし|-|-|なし|stall|
|あり|WAIT_REFILL|あり|任意|merge|
|あり|WAIT_REFILL|なし|任意|stall|
|あり|RESPOND|任意|任意|stall|

## 5. 最低検証パタン
|ID|条件|期待|
|---|---|---|
|VP-MSHR-01|4異line割当→5番目|4 entry、一意、5番目stall|
|VP-MSHR-02|全entry使用、同一line waiter空き|merge可能、追加memory cmdなし|
|VP-MSHR-03|同一line waiter満杯、別FREEあり|stall、重複割当なし|
|VP-MSHR-04|同一bank異line|別entry、line一致誤判定なし|
|VP-MSHR-05|command stallと別要求|payload保持、重複送信なし|
|VP-MSHR-06|mergeと同entry refill同時|新waiterも応答対象|
|VP-MSHR-07|response stall、別refill|宛先/data保持|
|VP-MSHR-08|最後responseと新規request同時|pre FREEのみ割当|
|VP-MSHR-09|RESPOND同一line再要求|stall、FREE後新規判断|
|VP-MSHR-10|各状態でreset|協調廃棄、旧応答なし|
oracleはline→entry map、waiter FIFO、送信済みフラグ、response ledger。実RTLのCAM/priority encoderをそのまま複製しない。性能/公平性の上限は追加仕様で定義する。
