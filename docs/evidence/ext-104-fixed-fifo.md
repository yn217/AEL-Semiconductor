# EXT-104 fixed FIFO candidate controls

Issue #220 remains pre-adoption. The existing #31 comparison entry is exercised
with a fixed, manually transcribed REQ-FIFO-007 read-accept condition. No
product code, approval state, source RTL or specification is changed.

Baseline `a54f1d01`, Windows, Python 3.10.9. Input versions are SHA-256 of
UTF-8 text with normalized newlines.

| Input | Digest |
| --- | --- |
| `examples/sync_fifo/specs/fifo.md` | `b2c40eb4a34abc018b85d15185d138b25170c365ab34c692c28461d1dcfbcdb5` |
| `examples/sync_fifo/rtl/sync_fifo.sv` | `859d1519a15fb0bc6484c89218ed52308771289b85a078ff02a464bb8e7b55be` |

The fixed controls distinguish the scoped match, a missing empty gate
counterexample, an unapproved mapping, and a registered response outside the
continuous-assignment comparison. The last case is outside this checker's
scope. It makes no claim about the response's correctness.

```sh
python -B -m unittest discover -s tests/unit -p test_ext104_fixed_fifo_candidate.py
```

Result 2 tests passed, including four status controls. This is a bounded
scalar combinational check. General SystemVerilog equivalence, sequential
behavior, independently reviewed mappings and adoption remain unresolved.
The parent decision must establish the target stage, supported types and
authority before any product expansion or acceptance.
