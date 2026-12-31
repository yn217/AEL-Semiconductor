"""49-AT and DFT-D acceptance for a provisional scan/MBIST fixture."""
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import dft_contract as dft


class DftAcceptance(unittest.TestCase):
    def test_49_at_01_at_02_and_d01(self):
        assignments = [dict(memoryRef="M1", algorithmRef="ALG")]
        self.assertEqual(dft.check_memory_assignment(["M1"], assignments)["status"], "ok")
        missing = dft.check_memory_assignment(["M1", "M2"], assignments)
        self.assertEqual(missing["status"], "violation")
        self.assertIn(dict(code="UNASSIGNED_MEMORY", memoryRef="M2"), missing["findings"])

    def test_49_at_03_and_d02_d03_d04(self):
        events = dict(start="start", done="done", fail="fail", repair=None, recovery_init=None)
        result = dft.check_memory_test_expectations(events, "none")
        self.assertEqual((result["events"]["repair"], result["events"]["recovery_init"]),
                         ("not_applicable", "unknown"))
        self.assertEqual((dft.scan_phase(True, False), dft.scan_phase(False, True)), ("shift", "capture"))
        self.assertEqual((dft.memory_result(True, True, True), dft.memory_result(False, None, None)),
                         ("fail", "not_run"))

    def test_49_at_05_and_d05(self):
        self.assertEqual(dft.check_atpg_config("cfg1", "cfg1"), "ok")
        self.assertEqual(dft.check_atpg_config("cfg0", "cfg1"), "stale")
        self.assertEqual(dft.check_atpg_config(None, "cfg1"), "unknown")

    def test_49_at_04_navigation_callbacks(self):
        subprocess.run(["node", "--test", str(ROOT / "tests/dft-364-navigation.test.mjs")], check=True,
                       capture_output=True, text=True)


if __name__ == "__main__":
    unittest.main()
