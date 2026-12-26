import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import registered_coverage as coverage


class RegisteredCoverageTest(unittest.TestCase):
    def test_axes_exclusions_and_stale_runs(self):
        model = SimpleNamespace(profile="p", valid_traces={"T"}, runs={"E": "current", "OLD": "stale"}, by_kind={
            "VerificationObligation": [dict(id="O", profileId="p", applicability="applicable", requirementId="R"),
                                       dict(id="N", profileId="p", applicability="NA")],
            "VerificationPattern": [dict(id="P", kind="VerificationPattern", profiles=["p"], expected=[dict(id="C", obligationRefs=["O"])])],
            "Trace": [dict(id="T", scope=["p"], relation="observed_by", **{"from": dict(id="P", fieldId="C")})],
            "EvidenceRun": [dict(id="E", provenance="demo", results=[dict(patternId="P", checkpointId="C", status="pass")]),
                            dict(id="OLD", results=[dict(patternId="P", checkpointId="C", status="pass")])],
        })
        index = coverage.build(model)
        self.assertEqual((index["total"], index["applicable"], index["other"]), (2, 1, 1))
        self.assertEqual(index["counts"], dict(patterns=1, sourceLinks=1, currentRuns=0, recordedPass=0))
        self.assertEqual(coverage.page(index, gaps=True)["items"][0]["id"], "O")
