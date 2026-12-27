# L2 MSHR 独立 oracle 対照

対象は REM-049、OPC-AT-03。RTL 基準は
`ffcec2ed80ea73b2bb516153e338888db64b28f3`。仕様から導いた line map と
waiter FIFO を使用し、RTL の内部信号は参照しない。

WSL Linux、Verilator 5.052（conda-forge build）で実行した。正常対照は
`normal_control.log`、一時コピーへの故障注入は `fault_control.log` に記録した。
正常対照は full、merge、respstall の seed 1。故障対照は bank 反転、
応答 ID 反転、refill 時の早期解放、空き entry を要求する誤 merge、
waiter 満杯時の誤割当を使用した。各故障には指定した oracle checkpoint の
失敗を要求する。各条件を SVA 有無で別々に実行した。

```sh
python3 -B -c "import sys,unittest;sys.path.insert(0,'tests/oracles');import test_l2_mshr_rtl_oracle as m;s=unittest.TestSuite([m.L2MshrRtlOracleTest('test_boundary_controls_reach_independent_checkpoints')]);r=unittest.TextTestRunner(verbosity=2).run(s);sys.exit(not r.wasSuccessful())"
```

ログ出力先は `L2_MSHR_LOG_DIR` で指定できる。独立した人による gold の
査読と Windows ネイティブ実行は未実施。SVA 実行は物理的な検証を保証しない。
