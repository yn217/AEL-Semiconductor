"""EXT-115 candidate: exclusive single-edge vectors (OWN-E1..E8) and collision/parallel classification."""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import resource_ownership as ro


def ev(res, owner="A", time=1, ref="r"):
    return dict(resourceKey=res, ownerKey=owner, time=time, evidenceRef=ref)


class Ownership(unittest.TestCase):
    def test_vectors(self):
        data = json.loads((ROOT / "tests/contracts/resource-ownership-vectors.json").read_text(encoding="utf-8"))
        for v in data["vectors"]:
            r = ro.exclusive_edge(v["pre"], v["release"], v["acquire"], v["policy"])
            got = "fail" if r["status"] == "violation" else r["owner"]
            self.assertEqual(got, v["expected"], v["id"])

    def test_unspecified_policy_is_unknown(self):
        r = ro.exclusive_edge("A", "A", "B", "unspecified")
        self.assertEqual(r["status"], "unknown")
        with self.assertRaises(ValueError):
            ro.exclusive_edge(None, None, "A", "bogus")

    def test_collision_vs_parallel(self):
        k = ["i0", "mshr", [0]]
        self.assertEqual(ro.classify_pair(ev(k, "A"), ev(k, "B"))["status"], "collision")
        self.assertEqual(ro.classify_pair(ev(k, "A"), ev(["i0", "mshr", [1]], "B"))["status"], "parallel")
        self.assertEqual(ro.classify_pair(ev(k, "A"), ev(k, "A"))["status"], "same_owner")
        self.assertEqual(ro.classify_pair(ev(k, "A", 1), ev(k, "B", 2))["status"], "parallel")

    def test_missing_evidence_holds(self):
        k = ["i0", "mshr", [0]]
        for field in ("ownerKey", "time", "evidenceRef", "resourceKey"):
            b = ev(k, "B")
            b[field] = None
            self.assertEqual(ro.classify_pair(ev(k, "A"), b)["status"], "hold", field)


if __name__ == "__main__":
    unittest.main()
