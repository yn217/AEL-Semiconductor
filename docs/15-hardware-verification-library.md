# 15 半導体IP別 検証観点ライブラリ v0.3

## 1. 目的と適用
09の共通観点をIP特有の条件に展開するための設計カタログ。テンプレートは検証候補であり、個別チップへの必須仕様を意味しない。M3以降に機械可読ルールとして順次実装。MVPのFIFO fixtureには手動で適用する。
各テンプレートは templateId, version, ipKind, triggerFacts, requirementRefs, parameters, conditionPartitions, checkpointSuggestions, observables, applicability, exclusions, source を持つ。仕様が決めていない挙動はTBD。プロトコル版、構成、実装選択を確認し、不適用を人が承認。

## 2. 同期FIFO
|ID|観点|確認する条件・判定|
|---|---|---|
|FIFO-01|受付|empty/middle/full × read/writeの4組合せ、reset時|
|FIFO-02|境界|occupancy=0/1/DEPTH-1/DEPTH、full/empty遷移|
|FIFO-03|保持|拒否write時pointerと格納データ、拒否read時read pointer|
|FIFO-04|同時|full/emptyでの優先・bypass方針、中間でoccupancy不変|
|FIFO-05|順序|連続データ、同一値、wrap前後、データ欠落/重複なし|
|FIFO-06|構成|DEPTH=1、非2冪、幅最小/最大（サポート時のみ）|
|FIFO-07|応答|read latency、valid、fall-through、backpressure方針|
|FIFO-08|reset|空/中間/満杯/アクセス中、解除直後|
|FIFO-09|エラー|overrun/underrunの通知と回復（仕様がある場合）|
|FIFO-10|長期|繰返しwrap、random負荷、終了時のscoreboard整合|
サンプルのfull同時read/writeはreadのみ受理。一般FIFOへ強制しない。

## 3. 非同期FIFO / CDC
|ID|観点|確認する条件・判定|
|---|---|---|
|AF-01|domain|write/read側クロック、reset関係、クロック比・位相|
|AF-02|pointer|Gray/別方式の前提、各domainのpointer更新、wrap|
|AF-03|同期|同期段数、構造、reconvergence、reset解除|
|AF-04|flag|full/emptyの安全側遅延、局所受付、同期遅延|
|AF-05|負荷|速いwrite/遅いread、逆条件、独立停止再開|
|AF-06|reset|片側resetの許容/禁止、データ廃棄規約、再同期|
|AF-07|順序|非同期での欠落/重複、scoreboard整合|
|AF-08|物理制約|Gray busのskew/最大遅延、CDC制約と証跡|
デジタルsimulationのみでmetastability安全を証明しない。Gray pointer方式を採用していないIPでは該当テンプレートを除外。

## 4. Arbiter / Switch
|ID|観点|確認する条件・判定|
|---|---|---|
|ARB-01|要求数|0、1、全request、任意競合組合せ|
|ARB-02|grant|onehot/onehot0、多grant設計では許容量|
|ARB-03|方針|fixed/round-robin/weighted、同priority、pointer wrap|
|ARB-04|backpressure|grant保持、受理なしでの再調停可否|
|ARB-05|fairness|対象仮定、bounded wait、継続/断続要求、starvation|
|ARB-06|lock|burst/atomic/lock中のgrant維持と解除|
|ARB-07|reset|grant、priority state、解除後初回調停|
|ARB-08|throughput|連続受理、空きslot、複数出力の独立性|
優先順位・公平性・遅延上限は設計方針で異なる。テンプレートの既定で決めない。

## 5. AXI系インターフェース
AXI4/AXI4-Lite等の版と対象channel、役割、optionを固定してから使用する。以下は網羅的なプロトコル規範ではない。
|ID|観点|確認する条件・判定|
|---|---|---|
|AXI-01|handshake|各channel VALID/READY、stall、transfer、保持|
|AXI-02|独立性|AW/Wの到着順、AR/R、B、並列要求|
|AXI-03|burst|対応burst種別、LEN/SIZE、alignment、境界、LAST|
|AXI-04|write|WSTRB、部分write、address/data対応|
|AXI-05|ID/order|対応ID、同ID順序、異ID順序規約、response対応|
|AXI-06|outstanding|上限、満杯時受付、同時release/allocation|
|AXI-07|response|正常/エラー応答、対象外アドレス、回復|
|AXI-08|backpressure|各channel独立停止、長期停止、再開|
|AXI-09|reset|transaction中reset、未完了応答の扱い|
|AXI-10|負荷|read/write同時、混在burst、帯域、latency|
インターフェース仕様がAXI4-Liteならburst/ID等の不適用条件を記録する。既存の公式規格・社内仕様に照らし合わせて個別ルール化する。

## 6. Cache / MSHR
|ID|観点|確認する条件・判定|
|---|---|---|
|CACHE-01|hit/miss|read/write、valid/dirty、tag一致/不一致|
|CACHE-02|同一line|並行miss、merge、MSHR重複割当、waiter上限|
|CACHE-03|資源|MSHR/writeback/refill queue満杯、同時free/alloc|
|CACHE-04|replacement|invalid優先、policy、dirty evictionとwriteback|
|CACHE-05|refill|beat順序、partial、error、要求との照合|
|CACHE-06|競合|bank/set/port競合、read/write同時、hazard|
|CACHE-07|順序|response ID、重複/欠落、ordering制約|
|CACHE-08|維持|flush/invalidate、処理中要求、barrier|
|CACHE-09|整合性|coherence状態/競合/snoop（対応時のみ）|
|CACHE-10|構成性能|way/bank/line size、帯域、miss latency、負荷|
同一line MSHR複数割当の可否は設計依存。禁止をテンプレートだけで要求にしない。

## 7. NoC / DMA
|ID|観点|確認する条件・判定|
|---|---|---|
|NOC-01|routing|宛先、経路、到達不能、routing table変更|
|NOC-02|credit|初期値、消費/返却、上限/下限、同時変化|
|NOC-03|buffer|VC/FIFO full、head-of-line blocking、回復|
|NOC-04|packet|head/body/tail、長さ、packet lock、interleave|
|NOC-05|fairness|競合、QoS、優先度、前提付き待ち時間|
|NOC-06|進行性|deadlock/livelock検討、環境仮定、formal/解析証跡|
|NOC-07|reset|credit再初期化、片側reset、in-flight packet|
|DMA-01|descriptor|合法/不正、length=0、境界、chain|
|DMA-02|転送|address/length/stride、partial、alignment|
|DMA-03|資源|複数channel、outstanding、read/write queue|
|DMA-04|順序|write data選択、last beat、response対応|
|DMA-05|異常|abort、timeout、bus error、部分完了、再開|
|DMA-06|通知|completion、interrupt、重複/欠落、mask|
|DMA-07|性能|複数channel負荷、帯域、backpressure、fairness|

## 8. 適用・展開の手順
ComponentにipKindを明示する（推定は候補）。テンプレートのtriggerFactsに対して仕様から根拠を採取。観点ごとにapplicable/NA/undecidedを登録。適用時はleaf要求/受入条件を関連付け、境界条件・組合せを展開し、既存パタンを照合。未定義仕様はTBDへ。各パタンに検出すべき故障、checkpoint、観測方法を登録。
組合せ爆発対策: 仕様で必須の組合せを優先、等価分割、pairwise等は補助手法。安全性・順序性・優先度に関わる必須高次組合せをpairwiseだけで省かない。到達不能は理由と根拠を保存。
受入: テンプレート版差、NA承認、未定義仕様、境界条件漏れ、重複、profile適用差を検証。未検証のテンプレートを網羅性保証と称さない。
