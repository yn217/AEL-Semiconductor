import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ai_context_management import collect_context


def unit(uid, layer, tokens=10, **kw):
    return dict({"unitId": uid, "artifactId": "A", "span": [0, 1], "rawDigest": "d" + uid,
                 "sourceLayer": layer, "tokens": tokens}, **kw)


def ids(manifest):
    return [u["unitId"] for u in manifest["providedUnits"]]


class CollectContextTest(unittest.TestCase):
    def test_layer_order_and_determinism(self):
        units = [unit("rtl", "rtl"), unit("pat", "existing_patterns"), unit("st", "structure"),
                 unit("tm", "terms"), unit("ref", "references"), unit("ch", "chapter_rules"),
                 unit("acc", "acceptance"), unit("src", "target_source")]
        a = collect_context(["T"], units, token_budget=1000, search_queries=["q"])
        b = collect_context(["T"], list(reversed(units)), token_budget=1000, search_queries=["q"])
        self.assertEqual(a, b)
        self.assertEqual(ids(a["manifests"][0]), ["acc", "src", "ch", "ref", "tm", "st", "pat", "rtl"])
        self.assertEqual(a["manifests"][0]["searchQueries"], ["q"])
        self.assertEqual(a["manifests"][0]["candidateCount"], 8)

    def test_budget_omits_optional_keeps_required(self):
        units = [unit("src", "target_source", 50, required=True), unit("rtl", "rtl", 60),
                 unit("tm", "terms", 30), unit("req_rtl", "rtl", 20, required=True)]
        m = collect_context(["T"], units, token_budget=100)["manifests"][0]
        self.assertEqual(ids(m), ["src", "tm", "req_rtl"])
        self.assertIn("src", ids(m))
        self.assertIn("req_rtl", ids(m))
        self.assertEqual([o["unitId"] for o in m["omittedUnits"] if o["reason"] == "budget"], ["rtl"])
        self.assertLessEqual(m["estimatedTokens"], 100)

    def test_required_over_budget_splits_per_target(self):
        units = [unit("a", "target_source", 60, required=True, targetKey="X"),
                 unit("b", "target_source", 60, required=True, targetKey="Y"),
                 unit("r", "chapter_rules", 20, required=True)]
        res = collect_context(["X", "Y"], units, token_budget=100)
        self.assertEqual(res["status"], "split")
        self.assertEqual([ids(m) for m in res["manifests"]], [["a", "r"], ["b", "r"]])

    def test_unsplittable_is_blocked_without_truncation(self):
        units = [unit("a", "target_source", 80, required=True), unit("b", "terms", 40, required=True)]
        res = collect_context(["X"], units, token_budget=100)
        self.assertEqual(res["status"], "blocked")
        self.assertEqual(res["manifests"][0]["providedUnits"], [])
        self.assertIn("reason", res["manifests"][0])
        res = collect_context(["X", "Y"], units, token_budget=100)
        self.assertEqual(res["status"], "blocked")

    def test_reference_cycle_stops_and_missing_recorded(self):
        units = [unit("a", "target_source", refs=["b"]), unit("b", "references", refs=["a", "zz"])]
        m = collect_context(["T"], units, token_budget=100)["manifests"][0]
        self.assertEqual(ids(m), ["a", "b"])
        self.assertEqual(m["visited"], ["a", "b", "zz"])
        self.assertEqual([(o["unitId"], o["reason"]) for o in m["omittedUnits"]], [("zz", "missing")])

    def test_exclusion_reasons(self):
        units = [unit("ok", "terms"), unit("deny", "terms", artifactId="B"),
                 unit("weird", "unknown_layer"), unit("notok", "terms", tokens=None),
                 unit("nr", "terms", relevant=False)]
        m = collect_context(["T"], units, token_budget=100, artifact_allowlist=["A"])["manifests"][0]
        self.assertEqual(ids(m), ["ok"])
        reasons = {o["unitId"]: o["reason"] for o in m["omittedUnits"]}
        self.assertEqual(reasons, {"deny": "denied", "weird": "unsupported",
                                   "notok": "unsupported", "nr": "not_relevant"})

    def test_duplicate_unit_id_rejected(self):
        m = collect_context(["T"], [unit("a", "terms"), unit("a", "rtl")], token_budget=100)["manifests"][0]
        self.assertEqual(ids(m), ["a"])
        self.assertEqual(m["omittedUnits"][0]["reason"], "unsupported")

    def test_boundary_exact_budget(self):
        m = collect_context(["T"], [unit("a", "terms", 100, required=True)], token_budget=100)
        self.assertEqual(m["status"], "ready")
        m = collect_context(["T"], [unit("a", "terms", 101, required=True)], token_budget=100)
        self.assertEqual(m["status"], "blocked")


if __name__ == "__main__":
    unittest.main()
