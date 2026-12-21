import copy
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from model_loader import load_transaction_ordering

COMMON = {"schemaVersion": 1, "revision": 1, "lifecycle": "draft", "profileId": "P1",
          "baseSnapshotId": "S1", "instancePath": ["top", "u0"]}
UNKNOWN = {"state": "unknown"}


def rule():
    return dict(COMMON, id="ORD-1", kind="OrderingRule", scope="per-id", relation="in-order",
                exceptions=[], sourceAnchorRefs=["ANC-1"])


def contract():
    ev = lambda i: {"state": "defined", "ref": i}
    return dict(COMMON, id="TXC-1", kind="TransactionContract",
                identityScope={"state": "defined", "description": "per id", "sourceAnchorRefs": ["ANC-1"]},
                requestEvent=ev("EV-REQ"), acceptEvent=ev("EV-ACC"), completionEvent=UNKNOWN,
                responseEvent={"state": "notApplicable", "reason": "no response"},
                orderingRules=["ORD-1"], outstandingLimit={"state": "defined", "value": "0"},
                retryRule=UNKNOWN, abortRule=UNKNOWN, resetRule=UNKNOWN, sourceAnchorRefs=["ANC-1"])


def instance():
    return dict(COMMON, id="TXI-1", kind="TransactionInstance", contractRef="TXC-1", transactionKey="id=3",
                epoch="0", acceptSequence=UNKNOWN, events=["EV-REQ"], status=UNKNOWN,
                sourceAnchorRefs=["ANC-1"])


class TransactionOrderingModelTest(unittest.TestCase):
    def test_valid_keeps_unknown_distinct_from_zero(self):
        got = load_transaction_ordering([rule(), contract(), instance()], profile="P1", snapshot="S1")
        self.assertEqual(got["TXC-1"]["outstandingLimit"]["value"], "0")
        self.assertEqual(got["TXC-1"]["retryRule"], UNKNOWN)
        self.assertEqual(got["TXI-1"]["acceptSequence"], UNKNOWN)

    def bad(self, records, **kw):
        with self.assertRaises(ValueError):
            load_transaction_ordering(records, **kw)

    def test_missing_field_and_extra_field(self):
        c = contract(); del c["abortRule"]
        self.bad([rule(), c])
        c = contract(); c["guess"] = 1
        self.bad([rule(), c])

    def test_unknown_must_not_carry_value(self):
        c = contract(); c["outstandingLimit"] = {"state": "unknown", "value": "0"}
        self.bad([rule(), c])
        c = contract(); c["outstandingLimit"] = {"state": "defined", "value": "-1"}
        self.bad([rule(), c])
        c = contract(); c["retryRule"] = {"state": "defined", "description": "x", "sourceAnchorRefs": []}
        self.bad([rule(), c])

    def test_profile_snapshot_mismatch(self):
        self.bad([rule()], profile="P2")
        self.bad([rule()], snapshot="S2")

    def test_references(self):
        self.bad([contract()])
        i = instance()
        self.bad([rule(), i])
        i2 = copy.deepcopy(i); i2["profileId"] = "P2"
        self.bad([rule(), contract(), i2])
        self.bad([rule(), rule()])

    def test_rule_requires_anchor(self):
        r = rule(); r["sourceAnchorRefs"] = []
        self.bad([r])


if __name__ == "__main__":
    unittest.main()
