"""docs/40 §8.3 clock/reset exploration candidates: registration, obligation mapping, MTBF basis, unexplored vs out_of_scope."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import clock_reset_exploration as cx


def cand(cid, category="reset", **kw):
    return dict(dict(id=cid, category=category, operands={"x": 1}), **kw)


class Exploration(unittest.TestCase):
    def test_all_spec_categories_accepted_and_default_unexplored(self):
        res = cx.register([cand("C%d" % i, c) for i, c in enumerate(cx.CATEGORIES)])
        self.assertEqual(res["errors"], [])
        self.assertEqual({r["status"] for r in res["candidates"]}, {"unexplored"})
        self.assertEqual({r["review"] for r in res["candidates"]}, {"draft"})

    def test_rejects_bad_rows_without_repair(self):
        res = cx.register([cand("A"), cand("A"), cand("B", "bogus"), cand("C", status="done"),
                           cand("D", status="out_of_scope"), cand("E", operands={}), "x"])
        self.assertEqual([e["code"] for e in res["errors"]],
                         ["ID_INVALID_OR_DUPLICATE", "CATEGORY_UNKNOWN", "STATUS_UNKNOWN",
                          "OUT_OF_SCOPE_REASON_MISSING", "OPERANDS_MISSING", "ID_INVALID_OR_DUPLICATE"])
        self.assertEqual(len(res["candidates"]), 1)

    def test_unexplored_distinct_from_out_of_scope_and_unregistered(self):
        rows = [cand("A", "reset", obligationRefs=["OB1"]),
                cand("B", "reset", status="out_of_scope", reason="no reset in IP", obligationRefs=["OB1"]),
                cand("C", "mode", status="explored", obligationRefs=["OB1"])]
        cov = cx.coverage(rows, ["OB1"])
        self.assertEqual(cov["categories"]["reset"], dict(explored=0, unexplored=1, out_of_scope=1))
        self.assertIn("pulse_width_interval", cov["notRegistered"])
        self.assertNotIn("reset", cov["notRegistered"])
        self.assertIsNone(cov["complete"])

    def test_obligation_mapping_unmapped_and_unknown_refs(self):
        cov = cx.coverage([cand("A"), cand("B", obligationRefs=["NOPE"]), cand("C", obligationRefs=["OB1"])], ["OB1"])
        self.assertEqual(cov["unmapped"], ["A"])
        self.assertEqual(cov["unknownObligationRefs"], ["B"])

    def test_errors_never_complete(self):
        self.assertFalse(cx.coverage([cand("A", "bogus")], [])["complete"])

    def test_mtbf_requires_technology_basis(self):
        self.assertEqual(cx.mtbf({"mtbfSeconds": 1e9})["status"], "unknown")
        self.assertEqual(cx.mtbf({"technologyBasis": " ", "mtbfSeconds": 1e9})["status"], "unknown")
        self.assertEqual(cx.mtbf({"technologyBasis": "lib X 7nm", "mtbfSeconds": -1})["status"], "unknown")
        ok = cx.mtbf({"technologyBasis": "lib X 7nm", "mtbfSeconds": 1e9})
        self.assertEqual((ok["status"], ok["safetyClaim"]), ("stated", "none"))
        self.assertEqual(cx.mtbf(None)["status"], "unknown")


if __name__ == "__main__":
    unittest.main()
