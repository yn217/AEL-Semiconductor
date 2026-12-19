# 非同期FIFOイベントOracle v0.37（候補）
## 1. 原文と範囲
examples/async_fifo/specs/async_fifo.md のREQ-AF-001〜007、32×8、4bit pointer、独立wclk/rclk。厳密flag解除cycle、ready解除段数は原文未確定。固定系列のready/flagは条件付き観測例でありDUTへの固定期待値ではない。
## 2. イベント形式
tickはns単位の非負正規10進文字列、BigInt比較、group間厳密増加。kind=reset_assert/reset_deassert/edges。edgesはdomainごと最大1件、edgeはdomain別0始まり連続、resetでも番号継続。resetとedgeの同tickは現候補で禁止、将来明示優先契約が必要。request/dataは入力、ready/flagはsample観測条件、accept/postPointer/postValid/postDataは条件付き期待値。read側data入力は予約0。readyはsample値でありpost値ではない。前回両ready観測後にのみtraffic開始する保守的fixture制約。reset後rd_data=0は参照モデル初期化仮定であり原文は値を明示しないためDUT必須比較にはしない。
## 3. 独立ledger
同tick全edgeを共通pre queueから評価し、readはpre head、writeは末尾、最後に一括更新。pre空のread、pre満杯のwriteを拒否する安全検査。受理はlocal ready/request/flagから算出し観測acceptと比較。pointerはmod16、送信Grayはb XOR (b>>1)、受理更新のHamming距離1。受信Grayの飛び越しは許容。flagを唯一の正解にしない。別checkerで同期段2、stage1直接利用禁止、local pointer反映、同期済み相手pointerとの関係を確認する。今回のrunnerはこの別checkerを実装しない。
## 4. 固定系列
AF-SEQ-01: 独立edge、保守的empty、同tick read/write、順序41→42。AF-SEQ-02: read clock停止中のreset解除待ち、両ready後write、非edge共通reset、旧データ廃棄。tickは観測event例で連続周期clock generatorではない。異周波数・位相掃引、full、wrap、clock再開後の満杯回復は後続。
## 5. 判定
条件付きledger一致とflag/ready正当性を別判定。未観測同期段、物理skew、RDC、metastability、解除期限はunknownまたは別証跡。今回23 domain edgeを参照計算で確認。実RTL、Node runner自体、schema validator、独立goldレビューは未実施。正式schema未変更。次工程で型schema、観測結果schema、flag/同期checker、negative vectorsを追加。
## 6. 評価用RTLでの実行（#201）
`tests/async_fifo_oracle.py` は `examples/async_fifo/verif/async_fifo_trace_tb.sv` のポート記録だけを読み、RTL内部（pointer・同期段・memory）とRTLのflag式を使わない。同tickのedgeは共通pre、受付は局所条件、順序と0..DEPTHは独立ledgerで判定する。flagは厳密cycleを固定せず窓で判定する: 相手側の受理数を自edgeの直前（R_new）とLAG=3 edge前（R_old）で数え、W-R_new>=DEPTHならfull必須、W-R_old<DEPTHならfull禁止（emptyも同様）。場面はFW・FR・非整数比とwrap・read clock停止・write clock停止・データありreset（解除前の要求あり）・同時edge。正常対照を `normal.jsonl`、RTL故障8種を `faults.jsonl` に分け、各故障に想定検出点を固定する。build失敗は検出扱いにしない。ポートだけを見るSVA（`async_fifo_port_sva.sv`、局所受付・応答の追従と保持・ready前の受付禁止）を同じシミュレーションで動かし、Oracleの判定とは別の項目として記録する。形式検証、仕様変異の独立レビュー、実装者以外の独立査読は未実施。
