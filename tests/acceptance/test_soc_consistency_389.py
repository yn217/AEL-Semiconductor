import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests" / "unit"), str(ROOT)]
from test_soc_consistency import contract, CTX
from sael.analysis.soc_consistency_view import load_view


class SocViewAcceptance(unittest.TestCase):
    def test_pinned_diagnostics_and_exploration(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "analysis/soc-consistency.json"
            path.parent.mkdir()
            c = dict(contract(), snapshotId="S1")
            c["addressSpaceRefs"][1].update(base=8, sourceAnchors=["B1"])
            c["addressSpaceRefs"][0]["sourceAnchors"] = ["A1"]
            plan = dict(snapshotRef="S1", profileRef="P1",
                        ipBindings=[dict(instanceRef="u_a", versionDigest="v1"),
                                    dict(instanceRef="u_b", versionDigest="v1")],
                        operations=[dict(instanceRef="u_a", operationRef="read"),
                                    dict(instanceRef="u_b", operationRef="write")],
                        obligationRefs={"concurrent_operation": "OB1"})
            case = dict(id="C1", contract=c, ctx=CTX, explorationContract=plan,
                        anchors={a: dict(anchorId=a, instanceRef=i, role="spec")
                                 for a, i in (("A1", "u_a"), ("B1", "u_b"))})
            path.write_text(json.dumps(dict(snapshotId="S1", profileId="P1", cases=[case])), encoding="utf-8")
            view = load_view(root, snapshot="S1", profile="P1")
            result = view["items"][0]["result"]
            self.assertEqual(result["verdict"], "FAIL")
            overlap = next(f for f in result["findings"] if f["ruleId"] == "addr.overlap")
            self.assertEqual([a["anchorId"] for a in overlap["sourceAnchors"]], ["A1", "B1"])
            self.assertEqual(result["exploration"]["rows"][0]["obligationRef"], "OB1")
            self.assertEqual(load_view(root, snapshot="S2", profile="P1")["status"], "stale")
            self.assertEqual(load_view(root, snapshot="S1", profile="P2")["items"], [])

    def test_missing_file_is_unknown(self):
        with tempfile.TemporaryDirectory() as root:
            self.assertEqual(load_view(root, snapshot="S1", profile="P1")["status"], "unknown")


if __name__ == "__main__":
    unittest.main()
