import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import pattern_reduction as pr
from gap_refutation import refute


def obligation(oid):
    return dict(id=oid, variables={"a": [0, 1]}, expectations={"0": "x", "1": "y"},
                requiredCheckpoint=dict(observable="o", phase="post"), sourceRefs=["spec#1"])


def checkpoint(assignments):
    return dict(id="cp", status="approved", observable="o", phase="post", assignments=assignments)


def patterns():
    guard = dict(profileId="p", signatureVersion="1", resetAssumption="r", transactionId="t",
                 resourceCoordinate="c", terminationCondition="e", costUnit="case")
    return [dict(guard, id="OLD", cost=3,
                 covers=[dict(key="o1", basis="exact", sourceRefs=["spec#1"], evidenceRefs=["ev-old"]),
                         dict(key="o2", basis="exact", sourceRefs=["spec#1"])]),
            dict(guard, id="NEW", cost=2,
                 covers=[dict(key="o1", basis="exact", sourceRefs=["spec#1"]),
                         dict(key="o2", basis="exact", sourceRefs=["spec#1"])])]


class RefutationGateTest(unittest.TestCase):
    def setUp(self):
        self.clean = refute(obligation("o1"), [checkpoint([{"a": 0}, {"a": 1}])])
        self.refuted = refute(obligation("o1"), [checkpoint([{"a": 0}])])

    def test_control_clean_refutation_merges(self):
        self.assertEqual(self.clean["witnesses"], [])
        m = pr.build_merge_proposal("M", ["OLD"], ["NEW"], patterns(), "dg", [self.clean])
        self.assertTrue(m["approvable"])
        self.assertTrue(pr.reduction_gate(m, {"M1": "killed"}, {"M1": "killed"}, [self.clean])["approvable"])

    def test_merge_proposal_carries_review_refs(self):
        m = pr.build_merge_proposal("M", ["OLD"], ["NEW"], patterns(), "dg", [self.clean], review_refs=["R2", "R1"])
        self.assertEqual(m["reviewRefs"], ["R1", "R2"])
        self.assertEqual(pr.build_merge_proposal("M", ["OLD"], ["NEW"], patterns(), "dg")["reviewRefs"], [])

    def test_witness_blocks_proposal_and_gate(self):
        self.assertTrue(self.refuted["witnesses"])
        m = pr.build_merge_proposal("M", ["OLD"], ["NEW"], patterns(), "dg", [self.refuted])
        self.assertFalse(m["approvable"])
        self.assertEqual(m["refutedTargets"], ["o1"])
        self.assertFalse(pr.reduction_gate(m, {}, {})["approvable"])

    def test_gate_rejects_proposal_built_without_refutation(self):
        m = pr.build_merge_proposal("M", ["OLD"], ["NEW"], patterns(), "dg")
        self.assertTrue(m["approvable"])
        g = pr.reduction_gate(m, {}, {}, [self.refuted])
        self.assertFalse(g["approvable"])
        self.assertIn("refutation witness: o1", g["reasons"])

    def test_unrelated_refutation_does_not_block(self):
        other = refute(obligation("zz"), [checkpoint([{"a": 0}])])
        m = pr.build_merge_proposal("M", ["OLD"], ["NEW"], patterns(), "dg", [other])
        self.assertTrue(m["approvable"])

    def test_survivor_refuted_obligation_blocks(self):
        pats = patterns()
        pats[1]["covers"].append("o9")
        r = refute(obligation("o9"), [])
        m = pr.build_merge_proposal("M", ["OLD"], ["NEW"], pats, "dg", [r])
        self.assertFalse(m["approvable"])


class PreservationTest(unittest.TestCase):
    def test_evidence_and_alias_kept(self):
        m = pr.build_merge_proposal("M", ["OLD"], ["NEW"], patterns(), "dg")
        mp = {x["target"]: x for x in m["obligationMappings"]}
        self.assertEqual(mp["o1"]["evidenceRefs"], ["spec#1", "ev-old"])
        self.assertEqual(mp["o1"]["sourcePatternRefs"], ["OLD"])
        self.assertEqual(m["aliases"], [dict(oldId="OLD", replacedBy=["NEW"])])
        self.assertEqual(set(m["inputDigests"]), {"OLD", "NEW"})

    def test_apply_success_removes_old_and_returns_alias(self):
        store = {p["id"]: p for p in patterns()}
        m = pr.build_merge_proposal("M", ["OLD"], ["NEW"], patterns(), "dg")
        res, new = pr.apply_merge_proposal(m, store)
        self.assertTrue(res["applied"])
        self.assertEqual(set(new), {"NEW"})
        self.assertEqual(res["aliases"][0]["oldId"], "OLD")
        self.assertEqual(set(store), {"OLD", "NEW"})

    def test_apply_rejects_changed_digest_and_keeps_store(self):
        store = {p["id"]: p for p in patterns()}
        m = pr.build_merge_proposal("M", ["OLD"], ["NEW"], patterns(), "dg")
        store["NEW"] = dict(store["NEW"], covers=["o1"])
        res, new = pr.apply_merge_proposal(m, store)
        self.assertFalse(res["applied"])
        self.assertIn("digest changed: NEW", res["reasons"])
        self.assertIs(new, store)
        self.assertIn("OLD", new)

    def test_apply_rejects_non_approvable_and_late_refutation(self):
        store = {p["id"]: p for p in patterns()}
        m = pr.build_merge_proposal("M", ["OLD"], ["NEW"], patterns(), "dg")
        late = refute(obligation("o1"), [])
        res, new = pr.apply_merge_proposal(m, store, [late])
        self.assertFalse(res["applied"])
        self.assertEqual(set(new), {"OLD", "NEW"})
        bad = pr.build_merge_proposal("M", ["OLD"], ["GONE"], patterns(), "dg")
        self.assertFalse(pr.apply_merge_proposal(bad, store)[0]["applied"])


if __name__ == "__main__":
    unittest.main()
