import copy
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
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

    def test_common_fields_match_record_schema(self):
        import json
        rec = json.loads((ROOT / "contracts" / "schemas" / "record.schema.json").read_text(encoding="utf-8"))["$defs"]
        cand = json.loads((ROOT / "contracts" / "schemas" / "transaction-ordering-candidate.schema.json")
                          .read_text(encoding="utf-8"))["$defs"]
        self.assertEqual(cand["id"], rec["id"])
        self.assertEqual(cand["profile"], rec["profile"])
        table = rec["decisionTable"]["properties"]
        self.assertEqual(cand["text"], {"type": "string", "minLength": 1})
        for name in ("schemaVersion", "revision", "lifecycle", "instancePath"):
            for kind in ("transactionContract", "orderingRule", "transactionInstance"):
                got = copy.deepcopy(cand[kind]["properties"][name])
                if name == "instancePath":
                    got["items"] = cand["text"]
                self.assertEqual(got, table[name], (kind, name))
        self.assertEqual(cand["transactionContract"]["properties"]["baseSnapshotId"], {"$ref": "#/$defs/text"})
        self.assertEqual(table["baseSnapshotId"], cand["text"])

    def test_anchor_resolution(self):
        recs = [rule(), contract(), instance()]
        load_transaction_ordering(recs, anchor_ids={"ANC-1"})
        self.bad(recs, anchor_ids={"ANC-2"})
        c = contract(); c["retryRule"] = {"state": "defined", "description": "x", "sourceAnchorRefs": ["ANC-9"]}
        self.bad([rule(), c], anchor_ids={"ANC-1"})
        load_transaction_ordering(recs)

    def test_boundaries(self):
        r = rule(); r["revision"] = 9007199254740991
        load_transaction_ordering([r])
        for bad_rev in (0, 9007199254740992, "1", 1.5):
            r = rule(); r["revision"] = bad_rev
            self.bad([r])
        for path in ([], [""], "top"):
            r = rule(); r["instancePath"] = path
            self.bad([r])
        i = instance(); i["epoch"] = "00"
        self.bad([rule(), contract(), i])
        i = instance(); i["epoch"] = "-1"
        self.bad([rule(), contract(), i])
        i = instance(); i["acceptSequence"] = "007"
        self.bad([rule(), contract(), i])
        i = instance(); i["acceptSequence"] = "7"
        load_transaction_ordering([rule(), contract(), i])
        c = contract(); c["outstandingLimit"] = {"state": "defined", "value": "01"}
        self.bad([rule(), c])

    def test_lifecycle_and_version(self):
        for value in ("final", "Draft", "", None):
            r = rule(); r["lifecycle"] = value
            self.bad([r])
        for ok in ("draft", "reviewed", "approved", "deprecated"):
            r = rule(); r["lifecycle"] = ok
            load_transaction_ordering([r])
        for v in (0, 2, "1"):
            r = rule(); r["schemaVersion"] = v
            self.bad([r])

    def test_ordering_rule_cannot_be_unknown(self):
        r = rule(); r["scope"] = UNKNOWN
        self.bad([r])
        r = rule(); r["relation"] = ""
        self.bad([r])
        c = contract(); c["orderingRules"] = [UNKNOWN]
        self.bad([rule(), c])
        c = contract(); c["orderingRules"] = UNKNOWN
        self.assertEqual(load_transaction_ordering([c])["TXC-1"]["orderingRules"], UNKNOWN)
        c = contract(); c["orderingRules"] = ["ORD-1", "ORD-1"]
        self.bad([rule(), c])

    def test_exceptions_distinguish_unknown_from_none(self):
        r = rule(); r["exceptions"] = UNKNOWN
        self.assertEqual(load_transaction_ordering([r])["ORD-1"]["exceptions"], UNKNOWN)
        r = rule(); r["exceptions"] = []
        self.assertEqual(load_transaction_ordering([r])["ORD-1"]["exceptions"], [])
        r = rule(); r["exceptions"] = {"state": "defined", "value": []}
        self.bad([r])
        r = rule(); r["exceptions"] = {"state": "unknown", "reason": ""}
        self.bad([r])

    def test_reference_scope_must_match(self):
        r = rule(); r["baseSnapshotId"] = "S2"
        self.bad([r, contract()])
        c = contract(); c["baseSnapshotId"] = "S2"
        self.bad([rule(), c])
        r = rule(); r["profileId"] = "P2"
        self.bad([r, contract()])
        c = contract(); c["instancePath"] = ["top", "u1"]
        self.bad([rule(), c])
        i = instance(); i["baseSnapshotId"] = "S2"
        self.bad([rule(), contract(), i])

    def test_mixed_profile_snapshot_in_one_load_rejected(self):
        r2 = rule(); r2["id"] = "ORD-2"; r2["baseSnapshotId"] = "S2"
        self.bad([rule(), r2])
        r3 = rule(); r3["id"] = "ORD-3"; r3["profileId"] = "P2"
        self.bad([rule(), r3])


if __name__ == "__main__":
    unittest.main()
