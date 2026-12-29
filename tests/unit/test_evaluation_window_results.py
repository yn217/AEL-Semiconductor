import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import evaluation_window as ew
import performance_view as performance
import power_contract as power


class EvaluationResults(unittest.TestCase):
    def test_views_keep_measured_model_and_rejected_records_separate(self):
        spec = dict(pvt=dict(process="TT", voltage="0.8V", temperature="25C"),
                    clock=dict(clockRef="clk0", frequency="1GHz"), load="low", environment="soc",
                    measurement=dict(warmup="0", start="0", end="1ms", includeIncomplete=False))
        window = ew.window_from_spec(spec, "S1", "P1")
        other = ew.window_from_spec(dict(spec, load="high"), "S1", "P1")
        measured = ew.make_result(window, "measured", "bandwidth", "16", "run1")
        model = ew.make_result(window, "model", "bandwidth", "32", "peak1")
        stale = ew.make_result(other, "measured", "bandwidth", "8", "run2")
        records = [dict(r, id=str(i), snapshot="S1", profile="P1", snapshotId="S1", profileId="P1")
                   for i, r in enumerate((measured, model, stale))]
        pv = performance.build_view(dict(evaluationWindow=window, measurements=records), "S1", "P1")
        pw = power.build_view(dict(snapshotId="S1", profileId="P1", evidence=records), "S1", "P1", window)
        for view in (pv, pw):
            result = view["evaluationResults"]
            self.assertEqual([r["value"] for r in result["measured"]], ["16"])
            self.assertEqual([r["value"] for r in result["model"]], ["32"])
            self.assertEqual([r["source"] for r in result["rejected"]], ["run2"])

    def test_unbound_or_unattributed_records_never_enter_a_value_group(self):
        spec = dict(pvt=dict(process="TT", voltage="0.8V", temperature="25C"),
                    clock=dict(clockRef="clk0", frequency="1GHz"), load="low", environment="soc",
                    measurement=dict(warmup="0", start="0", end="1ms", includeIncomplete=False))
        window = ew.window_from_spec(spec, "S1", "P1")
        record = dict(ew.make_result(window, "measured", "bandwidth", "16", "run1"), snapshot="S1", profile="P1")
        records = [dict(record, source=""), dict(record, kind="unknown"), dict(record, profile="P2"),
                   dict(record, environment="synthesis"), dict(record, windowKey=None)]
        result = performance.build_view(dict(evaluationWindow=window, measurements=records), "S1", "P1")["evaluationResults"]
        self.assertEqual((result["measured"], result["model"]), ([], []))
        self.assertEqual(len(result["rejected"]), 5)
        self.assertTrue(all(r["reason"] for r in result["rejected"]))


if __name__ == "__main__":
    unittest.main()
