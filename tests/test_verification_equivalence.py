from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from verification_equivalence import normalize_signature, compare_exact


def base():
    return dict(profileId="P1", scopeRef="SCOPE", preconditionRefs=["C1", "C2"],
                stimulusSequence=[dict(id="S0", type="write", value=1), dict(id="S1", type="read", value=0)],
                temporalRelations=[dict(kind="same_edge", **{"from": "S0", "to": "S1"})],
                resourceRelations=[], expectedChecks=[dict(id="E1", stepRef="S1", text="full  is\n1")],
                obligationRefs=["O1"], semanticVersion="1")


class EquivalenceTest(unittest.TestCase):
    def test_ids_do_not_matter(self):
        b = base()
        b["stimulusSequence"][0]["id"], b["stimulusSequence"][1]["id"] = "X", "Y"
        b["temporalRelations"][0].update({"from": "X", "to": "Y"})
        b["expectedChecks"][0].update(id="Z", stepRef="Y")
        self.assertEqual(compare_exact(base(), b)["result"], "exact")

    def test_same_edge_symmetric_but_before_directed(self):
        b = base()
        b["temporalRelations"][0].update({"from": "S1", "to": "S0"})
        self.assertEqual(compare_exact(base(), b)["result"], "exact")
        a = base()
        a["temporalRelations"][0]["kind"] = "before"
        b["temporalRelations"][0]["kind"] = "before"
        r = compare_exact(a, b)
        self.assertEqual((r["result"], r["differingFields"]), ("not_exact", ["temporalRelations"]))

    def test_ordered_arrays_not_sorted(self):
        b = base()
        b["stimulusSequence"].reverse()
        self.assertEqual(compare_exact(base(), b)["result"], "not_exact")
        c = base()
        c["preconditionRefs"].reverse()
        self.assertEqual(compare_exact(base(), c)["differingFields"], ["preconditionRefs"])

    def test_values_profile_version_differ(self):
        for field, value in (("profileId", "P2"), ("semanticVersion", "2"), ("scopeRef", "S2")):
            b = base()
            b[field] = value
            self.assertEqual(compare_exact(base(), b)["differingFields"], [field])
        b = base()
        b["stimulusSequence"][0]["value"] = 2
        self.assertEqual(compare_exact(base(), b)["result"], "not_exact")

    def test_whitespace_only_for_search(self):
        b = base()
        b["expectedChecks"][0]["text"] = "full is 1"
        self.assertEqual(compare_exact(base(), b)["result"], "not_exact")
        x, y = normalize_signature(base()), normalize_signature(b)
        self.assertEqual(x["searchKey"], y["searchKey"])
        self.assertNotEqual(x["digest"], y["digest"])

    def test_missing_or_invalid_is_unknown(self):
        b = base()
        del b["profileId"]
        self.assertEqual(compare_exact(base(), b)["result"], "unknown")
        c = base()
        c["obligationRefs"] = "O1"
        self.assertEqual(normalize_signature(c)["status"], "unknown")
        d = base()
        d["extra"] = 1
        self.assertEqual(normalize_signature(d)["status"], "unknown")
        self.assertEqual(normalize_signature(None)["status"], "unknown")
        e = base()
        e["stimulusSequence"][0]["value"] = float("nan")
        self.assertEqual(normalize_signature(e)["status"], "unknown")

    def test_input_not_mutated(self):
        a = base()
        copy = deepcopy(a)
        normalize_signature(a)
        self.assertEqual(a, copy)


if __name__ == "__main__":
    unittest.main()
