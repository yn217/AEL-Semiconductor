# L29 非同期 FIFO 独立 Oracle

REM-036。仕様の受理と共有 pre-queue を基準に FW/FR、同時 edge、reset、full/empty を照合する。
固定 gold は実装者による仕様由来の候補で、独立した人手査読は未実施。
追加の固定 bind SVA は `tests/fixtures/async_fifo_reset_cdc_sva.sv` に置き、
両方向の第1同期段と reset 中の受付抑止を検査する。
RTL 原文は変更していない。

```powershell
python -B -m unittest discover -s tests/oracles -p test_async_fifo_oracle.py
python -B -m unittest discover -s tests/unit -p test_async_fifo_rtl.py
$env:PYTHONPATH='tests/oracles'
python -B -m unittest test_async_fifo_rtl_oracle.TraceParserTest
```

Windows 10、Python 3.10.9。Oracle 6件と trace parser 4件が成功。
RTL/SVA の実行は Verilator、構造検査は pyslang が環境にないため計5件をスキップ。
実RTLの故障対照、追加SVA、物理CDC/RDC、独立gold承認は未確認。
参照モデルの正常・故障対照は別ログに出力する。
