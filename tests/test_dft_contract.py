"""#361: docs/49 §9.2 analysis rules on small fixtures (DFT-D01..D05). Candidate contract."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import dft_contract as d


class Dft(unittest.TestCase):
    def test_mode_exclusion(self):
        f = dict(id="F", kind="functional", active=True)
        self.assertEqual(d.check_mode_exclusion([f, dict(id="T", kind="test", active=False)])["status"], "ok")
        self.assertEqual(d.check_mode_exclusion([f, dict(id="T", kind="test", active=True)])["status"], "violation")
        self.assertEqual(d.check_mode_exclusion([f, dict(id="T", kind="test")])["status"], "unknown")
        self.assertEqual(d.check_mode_exclusion([f, dict(id="T", kind="bist", active=False)])["status"], "unknown")
        with self.assertRaises(ValueError):
            d.check_mode_exclusion([dict(id="T", kind="test", active=1)])

    def test_clock_reset_switch(self):
        func = dict(clockRefs=["clk"], resetRules=["rst_n"])
        self.assertEqual(d.check_clock_reset_switch(dict(clockRefs=["clk"], resetRules=["rst_n"]), func)["status"], "ok")
        r = d.check_clock_reset_switch(dict(clockRefs=["tck"], resetRules=["rst_n"]), func)
        self.assertEqual((r["status"], r["switches"][0]["code"]), ("ok", "CLOCK_SWITCH"))
        self.assertEqual(d.check_clock_reset_switch(dict(clockRefs=["tck"], resetRules=[]), func)["status"], "violation")
        self.assertEqual(d.check_clock_reset_switch(dict(clockRefs=["clk"]), func)["status"], "unknown")

    def test_d03_shift_capture(self):
        self.assertEqual(d.scan_phase(True), "shift")
        self.assertEqual(d.scan_phase(False, True), "capture")
        self.assertEqual(d.scan_phase(False, False), "idle")
        self.assertEqual(d.scan_phase(False), "unknown")
        self.assertEqual(d.scan_phase(None, True), "unknown")
        self.assertEqual(d.check_scan_phases(dict(shift="a", capture="b"))["status"], "ok")
        self.assertEqual(d.check_scan_phases(dict(shift="a", capture="a"))["status"], "violation")
        self.assertEqual(d.check_scan_phases(dict(shift="a"))["status"], "unknown")

    def test_d01_memory_assignment(self):
        ok = [dict(memoryRef="m0", algorithmRef="march"), dict(memoryRef="m1", algorithmRef="march")]
        self.assertEqual(d.check_memory_assignment(["m0", "m1"], ok)["status"], "ok")
        r = d.check_memory_assignment(["m0", "m1", "m2"], ok)
        self.assertEqual([f["code"] for f in r["findings"]], ["UNASSIGNED_MEMORY"])
        r = d.check_memory_assignment(["m0"], ok + [dict(memoryRef="m0", algorithmRef="x")])
        codes = [f["code"] for f in r["findings"]]
        self.assertIn("DUPLICATE_ASSIGNMENT", codes)
        self.assertIn("ASSIGNED_NOT_TARGET", codes)
        self.assertEqual(d.check_memory_assignment(["m0"], [dict(memoryRef="m0")])["findings"][0]["code"], "NO_ALGORITHM")
        self.assertEqual(d.check_memory_assignment(None, ok)["status"], "unknown")
        self.assertEqual(d.check_memory_assignment([], [])["status"], "ok")

    def test_d02_events_separate(self):
        full = dict(start="s", done="d", fail="f", repair="r", recovery_init="i")
        self.assertEqual(d.check_memory_test_expectations(full, "repair")["status"], "ok")
        r = d.check_memory_test_expectations(dict(full, recovery_init=None), "repair")
        self.assertEqual((r["status"], r["events"]["recovery_init"]), ("unknown", "unknown"))
        self.assertEqual(d.check_memory_test_expectations(dict(full, done="s"), "repair")["status"], "violation")
        norepair = dict(full, repair=None)
        self.assertEqual(d.check_memory_test_expectations(norepair, "none")["events"]["repair"], "not_applicable")
        self.assertEqual(d.check_memory_test_expectations(norepair)["status"], "unknown")

    def test_d04_fail_vs_not_run(self):
        self.assertEqual(d.memory_result(False, None, None), "not_run")
        self.assertEqual(d.memory_result(True, True, True), "fail")
        self.assertEqual(d.memory_result(True, True, False), "pass")
        self.assertEqual(d.memory_result(True, False, None), "incomplete")
        self.assertEqual(d.memory_result(None, None, None), "unknown")
        self.assertEqual(d.memory_result(True, True, None), "unknown")

    def test_coverage_separate_and_d05(self):
        r = d.keep_coverage_separate([dict(kind="atpg", value=98), dict(kind="functional", value=70)])
        self.assertEqual((len(r["groups"]["atpg"]), len(r["groups"]["functional"]), r["status"]), (1, 1, "ok"))
        self.assertNotIn("combined", r)
        self.assertEqual(d.keep_coverage_separate([dict(kind="line", value=1)])["status"], "unknown")
        self.assertEqual(d.check_atpg_config("v1", "v2"), "stale")
        self.assertEqual(d.check_atpg_config("v1", "v1"), "ok")
        self.assertEqual(d.check_atpg_config(None, "v1"), "unknown")


if __name__ == "__main__":
    unittest.main()
