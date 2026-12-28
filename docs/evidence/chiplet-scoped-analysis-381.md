# Chiplet scoped analysis (#381)

The Core adapter evaluates explicitly anchored endpoint and runtime facts against
the selected snapshot/profile using chiplet_contract. Unresolved dies and stale
facts remain unknown. Physical checks are external; standard conformance and
behavior verification are not assessed.

Targeted test: python -B -m unittest discover -s tests/unit -p test_chiplet_scoped_analysis.py
(3 passed). Fixture evidence only.
