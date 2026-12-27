# L37 NoC credit evaluation RTL

Issue #210 / REM-050, OPC-AT-04. The isolated `examples/noc_credit/rtl/`
already contains the two-input, two-VC, one-output evaluation design. The
credit counter consumes on output acceptance and returns credits per VC.
The packet owner holds through stalls and is released on accepted tail.
The specification and RTL were unchanged in this verification pass.

Baseline `2978ce2c` (RTL introduced in `8911eab5`). Windows / WSL Ubuntu,
Verilator 5.052, GCC 10.5. The lint, minimum-pattern smoke and directed reset
tests passed (3 tests, 71.825 s). The smoke checks per-VC credit, contention,
stall, packet ownership and tail acceptance. A separate isolated mutation
changed owner acceptance to output presentation. It failed as expected with
`output valid, VC or payload changed before acceptance`.

```sh
export PATH=/tmp/sael-verilator5-20261216/prefix/bin:/usr/bin:/bin
export MAKEFLAGS='CXX=/tmp/sael-sim-20261226-1109/gcc/bin/g++ LINK=/tmp/sael-sim-20261226-1109/gcc/bin/g++ AR=ar'
python3 -B tests/rtl/test_noc_credit_rtl.py \
  NocCreditSmokeTest.test_rtl_lints_clean \
  NocCreditSmokeTest.test_minimum_patterns_pass \
  NocCreditSmokeTest.test_reset_discards_packet_and_restores_credit

python3 -B - <<'PY'
import importlib.util, tempfile
from pathlib import Path
s = importlib.util.spec_from_file_location('noc_smoke', Path('tests/rtl/test_noc_credit_rtl.py'))
m = importlib.util.module_from_spec(s)
s.loader.exec_module(m)
with tempfile.TemporaryDirectory() as d:
    code, output = m.run_smoke(d, ('noc_credit.sv',
        '.clk, .rst_n, .accept, .accept_type', '.clk, .rst_n, .accept(out_valid), .accept_type'))
    first = next(line for line in output.splitlines() if line.startswith('FAIL'))
    assert code != 0 and 'output valid, VC or payload changed before acceptance' in first
    print(first)
PY
```

The independent gold and UI connection are separate work. This run does not
establish network deadlock freedom, independent approval or Windows-native
simulation acceptance. Unspecified recovery after an environment violation
remains open.
