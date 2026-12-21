import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import arbitration_contract as ac

SPEC = (ROOT / "examples/axi_write_arbiter/specs/axi_write_arbiter.md").read_text(encoding="utf8")


class ArbitrationContractTest(unittest.TestCase):
    def setUp(self):
        self.c = ac.build_contract(SPEC, "s1", "p1")

    def test_contract_from_spec(self):
        self.assertEqual(len(self.c["requesters"]), 2)
        self.assertEqual(self.c["pointerReset"], 0)
        self.assertIn("owner + 1", self.c["pointerUpdate"]["formula"])
        self.assertEqual(self.c["fairness"]["bound"], "none-specified")
        self.assertIn("lock rule", self.c["unknowns"])

    def test_missing_sections_are_unknown(self):
        c = ac.build_contract("# empty", "s", "p")
        self.assertIsNone(c["pointerUpdate"])
        self.assertEqual(c["pointerReset"], ac.UNKNOWN)
        self.assertIn("requester count", c["unknowns"])

    def test_requester_table(self):
        self.assertEqual(ac.requester_table(self.c, [0, 1], "IDLE")["selected"], "initiator1")
        self.assertIsNone(ac.requester_table(self.c, [0, 0], "IDLE")["selected"])
        self.assertIsNone(ac.requester_table(self.c, [1, 0], "WRITE")["selected"])
        self.assertEqual(ac.requester_table(self.c, [1, 1], "IDLE")["selected"], ac.UNKNOWN)
        with self.assertRaises(ValueError):
            ac.requester_table(self.c, [1, 1, 1], "IDLE")

    def test_present_accept_complete_pointer(self):
        ev = [{"cycle": 1, "kind": "grant_present", "requester": 0},
              {"cycle": 2, "kind": "accept", "requester": 0},
              {"cycle": 5, "kind": "complete", "requester": 0}]
        t = ac.timeline(self.c, ev)
        self.assertEqual([e["pointerPost"] for e in t["events"]], [0, 0, 1])
        self.assertEqual(t["events"][1]["owner"], 0)
        self.assertEqual(t["issues"], [])

    def test_pointer_held_during_stall(self):
        ev = [{"cycle": 1, "kind": "grant_present", "requester": 1},
              {"cycle": 2, "kind": "grant_present", "requester": 1}]
        t = ac.timeline(self.c, ev)
        self.assertTrue(all(e["pointerPost"] == 0 for e in t["events"]))

    def test_anomalies_and_reset(self):
        t = ac.timeline(self.c, [{"cycle": 1, "kind": "accept", "requester": 0},
                                 {"cycle": 2, "kind": "bogus"}])
        self.assertEqual(len(t["issues"]), 2)
        ev = [{"cycle": 1, "kind": "grant_present", "requester": 1},
              {"cycle": 2, "kind": "accept", "requester": 1},
              {"cycle": 3, "kind": "complete", "requester": 1},
              {"cycle": 4, "kind": "reset"}]
        t = ac.timeline(self.c, ev)
        self.assertEqual(t["events"][2]["pointerPost"], 0)  # (1+1) mod 2
        self.assertEqual(t["events"][3]["pointerPost"], 0)

    def test_stale_on_snapshot_or_profile_change(self):
        self.assertEqual(ac.timeline(self.c, [], snapshot="s2")["status"], "stale")
        self.assertEqual(ac.timeline(self.c, [], profile="p2")["status"], "stale")
        self.assertEqual(ac.timeline(self.c, [], "s1", "p1")["status"], "current")


if __name__ == "__main__":
    unittest.main()
