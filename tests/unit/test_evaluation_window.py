from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import evaluation_window as ew

PVT = dict(process="tt", voltage="0.8", temperature="85")
CLK = dict(clockRef="CLK", frequency="1000")


MEASUREMENT = dict(warmup="10us", start="0", end="100us", includeIncomplete=False)


def win(wid="W1", env="soc", **kw):
    a = dict(snapshot_id="S1", profile_id="P1", pvt=PVT, clock=CLK, load="sat", environment=env)
    a.update(kw)
    return ew.bind_measurement(ew.make_window(wid, **a), MEASUREMENT)


class EvaluationWindowTest(unittest.TestCase):
    def test_fixed_and_key_depends_on_each_input_separately(self):
        base = win()
        self.assertTrue(base["fixed"])
        for kw in (dict(pvt=dict(PVT, voltage="0.7")), dict(clock=dict(CLK, frequency="500")),
                   dict(profile_id="P2"), dict(load="low"), dict(snapshot_id="S2")):
            self.assertNotEqual(base["key"], win(**kw)["key"], kw)

    def test_missing_inputs_unknown_not_defaulted(self):
        w = win(pvt=dict(PVT, temperature=""), load=None)
        self.assertFalse(w["fixed"])
        self.assertEqual(w["pvt"]["temperature"], "unknown")
        self.assertEqual(w["missing"], ["pvt.temperature", "load"])

    def test_missing_snapshot_and_rebinding_measurement(self):
        missing = win(snapshot_id=None)
        self.assertFalse(missing["fixed"])
        self.assertIn("snapshotId", missing["missing"])
        incomplete = ew.bind_measurement(win(), dict(start="10us", end="1us"))
        self.assertFalse(incomplete["fixed"])
        repaired = ew.bind_measurement(incomplete, MEASUREMENT)
        self.assertTrue(repaired["fixed"])
        self.assertEqual(repaired["missing"], [])
        self.assertEqual(repaired["key"], win()["key"])
        self.assertFalse(ew.applicability(ew.make_result(win(), "measured", "bw", "30", "run"), missing)[0])

    def test_measured_and_model_stay_separate(self):
        w = win()
        m = ew.make_result(w, "measured", "bw", "30", "run1")
        d = ew.make_result(w, "model", "bw", "32", "peak")
        rep = ew.report([m, d], w)
        self.assertEqual((rep["measured"], rep["model"], rep["rejected"]), ([m], [d], []))

    def test_synthesis_not_reused_for_soc(self):
        syn = ew.make_result(win("S", env="synthesis"), "model", "power", "1", "synth")
        ok, why = ew.applicability(syn, win())
        self.assertFalse(ok)
        self.assertIn("synthesis", why)

    def test_other_window_and_unfixed_target_rejected(self):
        r = ew.make_result(win(), "measured", "bw", "30", "run1")
        self.assertFalse(ew.applicability(r, win(load="low"))[0])
        self.assertFalse(ew.applicability(r, win(load=None))[0])

    def test_invalid_args(self):
        with self.assertRaises(ValueError):
            win(env="x")
        with self.assertRaises(ValueError):
            ew.make_result(win(), "guess", "bw", "1", "s")
        with self.assertRaises(ValueError):
            ew.make_result(win(), "model", "bw", "1", "")


if __name__ == "__main__":
    unittest.main()
