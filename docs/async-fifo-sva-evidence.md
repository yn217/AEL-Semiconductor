# 非同期FIFO SVA実行記録

`examples/async_fifo/verif/async_fifo_sva.sv` を評価RTLにbindする。
REQ-AF-001の受付、002のpointer/Gray、003の第2段更新、004のflag、
005のread validと未受理時のdata保持を16個のassert propertyで確認する。
同期第1段のfanout構造は `test_async_fifo_rtl.py` の構造検査が担当する。
データ順序と容量は独立キューで確認する。

Ubuntu 20.04 WSL、Verilator 5.034、G++ 10で以下を実行し、各1件成功。

* `python3 -m unittest discover -s tests -p test_async_fifo_rtl.py -k test_bound`

2件のうち故障対照はempty時のread抑止を除去したRTLで
`a_read_accept` の失敗を確認する。
物理CDC/RDC、全パラメータ構成、独立した仕様査読は未確認。
