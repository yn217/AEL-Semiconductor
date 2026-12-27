# L31 AXI write arbiter evaluation RTL

Issue #206 / REM-037, OPC-AT-04, OPC-D07. The existing isolated
`examples/axi_write_arbiter/rtl/axi_write_arbiter.sv` implements the two-requester
AW/W/B path. The directed bench checks AW ownership and payload during stall,
early W suppression, WLAST while stalled, B routing and reset. The original
specification and RTL remain unchanged.

On Windows 10 / WSL Ubuntu, Verilator 5.052 and GCC 10.5, the following
directed RTL test passed (1 test, 35.332 s). Baseline before this evidence
record is `4df23640` plus concurrent issue commits.

```sh
PATH=/tmp/sael-verilator5-20261216/prefix/bin:/usr/bin:/bin \
MAKEFLAGS='CXX=/tmp/sael-sim-20261226-1109/gcc/bin/g++ LINK=/tmp/sael-sim-20261226-1109/gcc/bin/g++ AR=ar' \
python3 -m unittest discover -s tests/unit -p test_axi_write_arbiter_rtl.py -k test_directed_stalls_and_resets
```

This is a directed simulation of the evaluation subset. Independent gold,
full AXI compliance and UI acceptance are outside this test.
