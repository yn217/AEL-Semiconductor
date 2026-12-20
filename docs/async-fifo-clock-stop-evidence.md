# 非同期FIFO クロック停止・再開の実行記録

REQ-AF-001/002/004/005/007、VP-AF-04/05を対象とする。
read clock停止中にwrite側が満杯で抑止すること、再開後にreadが進むこと、
write clock停止中にread側が空まで排出すること、再開後にwriteが進むことを
RTLシミュレーションで確認する。受理edgeで独立キューを更新し、順序と容量を照合する。

Ubuntu 20.04 WSL、Verilator 5.034、G++ 10で
`python3 -m unittest discover -s tests -p test_async_fifo_rtl.py -k test_two_clock_smoke_passes`
が1件成功。構文・elaborationもpyslangで確認した。
物理CDC/RDC、metastability、全位相・全停止区間の網羅は未確認。
