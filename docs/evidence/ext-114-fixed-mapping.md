# EXT-114 fixed mapping candidate controls

Issue #232 remains pre-adoption. Baseline `70987fd2`, Windows, Python 3.10.9.
The existing bit mapping candidate is exercised with manually specified
concatenation, reversal, sign/zero extension and truncation. The controls also
cover ascending declarations, reverse composition, missing widths, target holes,
overlap and out-of-range segments. No product behavior or source is changed.

Input versions are SHA-256 of UTF-8 text with normalized newlines.

| Input | Digest |
| --- | --- |
| `src/sael/core/bit_mapping.py` | `63415dc2d20d641fe1bea8cd5ae924b9cae67096694047a54423558aaa1633cd` |
| `docs/bit-mapping-trace-contract.md` | `ba7d67b9f91c016a6991631efbdf8ff2626a4f7507093562caea40afbb5a1484` |

```sh
python -B -m unittest discover -s tests/unit -p test_ext114_fixed_mapping_candidate.py
python -B -m unittest discover -s tests/unit -p test_bit_mapping.py
```

Results 3 and 7 tests passed, respectively. The candidate reports both
`unknown_width` and `target_hole` for an unresolved source width. The hole
cannot be treated as a confirmed missing mapping until the source is resolved.
These are synthetic two-state mappings. Actual RTL extraction, four-state
semantics, guarded drivers and multibeat behavior remain unverified. Adoption,
the target stage, supported types and approval authority require parent review.
