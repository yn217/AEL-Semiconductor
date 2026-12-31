import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlencode

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import coverage_report as report
import functional_coverage_api as api


def candidate():
    return dict(definitions=[dict(id="D", covergroupRef="CG", coverpointRefs=["CP"], crossRefs=["X"],
                                 sampleEvent="posedge clk", options={"goal": 90}, sourceAnchors=["A"])],
                bins=[dict(id="B", parentRef="X", kind="normal", rangeSpec="0", wildcard=False,
                           atLeast=1, weight=1, sourceAnchors=["A"], coord=[1, 2]),
                      dict(id="U", parentRef="X", kind="normal", rangeSpec="1", wildcard=False,
                           atLeast=1, weight=1, sourceAnchors=[])], measurements=[])


class CoverageContractGaps(unittest.TestCase):
    def test_coordinates_are_validated_and_missing_is_not_invented(self):
        data = candidate()
        self.assertEqual(report.check_functional_coverage(data), [])
        digest = report.functional_coverage_digest(data)
        data["bins"][0]["coord"] = [2, 3]
        self.assertEqual(report.functional_coverage_digest(data), digest)
        data["bins"][1]["coord"] = [2, 3]
        self.assertTrue(any("duplicate cross coordinate" in e for e in report.check_functional_coverage(data)))
        del data["bins"][1]["coord"]
        from functional_coverage import CoverageView
        view = CoverageView(data["definitions"], data["bins"], [], snapshot_id="s", profile="p")
        matrix = view.cross_matrix("X", "u", 2, 1, 3, 1)
        self.assertEqual((matrix["totalCells"], matrix["unplacedBins"]), (1, 1))
        self.assertEqual([c["binId"] for c in matrix["cells"]], ["B"])

    def test_synthetic_run_cannot_hit_and_source_resolves(self):
        data = candidate()
        digest = report.functional_coverage_digest(data)
        data["measurements"] = [dict(runId="R", definitionDigest=digest, instanceRef="u", binRef="B",
                                     hitCount=3, status="measured", toolMetricRefs=[])]
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "coverage.json"
            raw = json.dumps(data).encode()
            path.write_bytes(raw)
            artifact = dict(id="C", kind="Artifact", artifactKind="coverage", path=path.name,
                            profiles=["p"], contentHash=hashlib.sha256(raw).hexdigest())
            run = dict(id="EV", runId="R", profileId="p", provenance="synthetic", artifacts=[])
            model = SimpleNamespace(root=Path(root), snapshot_id="synthetic-test", profile="p",
                records={"C": artifact, "A": dict(id="A", kind="Anchor", artifact="C")},
                by_kind={"EvidenceRun": [run]}, runs={"EV": "current"}, resolved={"A"},
                anchor_spans={"A": dict(startLine=1, startColumn=1, endLine=1, endColumn=2)})
            query = urlencode(dict(op="cell", artifact="C", run="R", bin="B", instance="u"))
            status, result = api.respond(model, query)
            self.assertEqual(status, 200)
            self.assertEqual((result["runEvidence"], result["cell"]["state"], result["cell"]["hitCount"]),
                             ("synthetic", "unknown", None))
            self.assertEqual(result["cell"]["sourceLocations"][0]["id"], "A")
            first = api.load_view(model, "C", "R")[0]
            self.assertIs(first, api.load_view(model, "C", "R")[0])
            path.write_bytes(raw + b" ")
            with self.assertRaisesRegex(api.ApiError, "changed"):
                api.load_view(model, "C", "R")
