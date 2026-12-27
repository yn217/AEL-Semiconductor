from pathlib import Path
from types import SimpleNamespace
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]
from sael.analysis.clock_reset_exploration_preview import preview_clock_reset


def fixture():
    spec = dict(snapshotId="S", profileId="P", version="v1",
                pulseLimits={"pulse_width": dict(minimum=10, step=2, unit="ns", sourceAnchors=["A"])},
                outOfScope={"mux_switch_request": "no mux in this profile"},
                mtbf=dict(mtbfSeconds=1000))
    model = SimpleNamespace(snapshot_id="S", profile="P", by_kind={"VerificationObligation": [
        dict(id="OB1", profileId="P", snapshotId="S", specVersion="v1",
             candidateRefs=["CR-clock_run_stop-01", "CR-mode-01"]),
        dict(id="OLD", profileId="P", snapshotId="S", specVersion="v0",
             candidateRefs=["CR-clock_run_stop-02"])]})
    return spec, model


def run(spec, model):
    return preview_clock_reset(spec, model, snapshot_id="S", profile_id="P", version="v1")


class ClockResetPreviewTest(unittest.TestCase):
    def test_mapping_exclusions_unknown_and_technology_basis(self):
        spec, model = fixture()
        result = run(spec, model)
        self.assertEqual(result["mapping"]["mapped"], {"CR-clock_run_stop-01": ["OB1"]})
        self.assertIn("CR-mode-01", result["mapping"]["unknown"])
        self.assertTrue(result["mapping"]["outOfScope"])
        self.assertEqual(result["rejectedObligationIds"], ["OLD"])
        self.assertEqual(result["mtbf"]["status"], "unknown")
        self.assertFalse(result["behaviorVerified"])
        pulse = [c for c in result["candidates"] if c["category"] == "pulse_width_interval"]
        self.assertEqual({c["operands"]["pulse_widthValue"] for c in pulse}, {8, 10, 12})

    def test_stale_and_invalid_limits(self):
        spec, model = fixture()
        self.assertEqual(run(dict(spec, profileId="Q"), model)["status"], "stale")
        self.assertEqual(run(dict(spec, version="v2"), model)["status"], "stale")
        spec["pulseLimits"]["pulse_width"]["sourceAnchors"] = []
        with self.assertRaises(ValueError):
            run(spec, model)


if __name__ == "__main__":
    unittest.main()
