# L28 非同期 FIFO 評価用 RTL

対象は REM-036。基準 SHA は `45036ff665492dff97b870a6e2e4c30f247a4734`。
既存の `examples/async_fifo/rtl/async_fifo.sv` と同 example の smoke TB を使用した。
仕様の TBD は確定していない。

## 実行環境と結果

WSL Ubuntu 20.04、Verilator 5.48.0、G++ 10.5.0、Python 3.10、pyslang 11.0.0。
Verilator のビルドに必要な C++20 coroutine と pthread のオプションは環境側のコンパイララッパーで指定した。

```sh
python -B -m unittest discover -s tests/unit -p test_async_fifo_rtl.py -k SynchronizerStructureTest
python -B -m unittest discover -s tests/unit -p test_async_fifo_rtl.py -k test_two_clock_smoke_passes
python -B -m unittest discover -s tests/unit -p test_async_fifo_rtl.py -k test_bound_assertion_rejects_empty_read_fault
```

同期段構造の正常・故障注入検査は 2 件合格。実 RTL の 2 クロック smoke は 1 件合格。
smoke は Gray 遷移、ポインタ周回、データ順序、停止・再開、データ保持中の共通 reset と再開を検査する。
空 FIFO 読み出しの故障注入では、実シミュレーションで `a_read_accept` の違反を検出し、
期待した異常終了を確認した。対照試験は 1 件合格。

Windows ネイティブ実行、独立 gold、UI 接続、物理 CDC・メタステーブル性の検証は未実施。
これらの受入を本記録で認定しない。
