import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import power_order as po
import power_view
from power_exploration import register
import sys as _trace_sys
from pathlib import Path as _TracePath
_trace_sys.path.insert(0, str(_TracePath(__file__).resolve().parents[1]))
from unit.test_power_contract_exploration import contract
import sys as _trace_sys
from pathlib import Path as _TracePath
_trace_sys.path.insert(0, str(_TracePath(__file__).resolve().parents[1]))
from unit.test_power_contract_model import bundle


def ev(*ids):
    return [dict(id=i) for i in ids]


class PowerOrder(unittest.TestCase):
    def test_violation_has_basis(self):
        f = po.check_isolation_before_off(ev("power_off", "isolate"))["findings"]
        self.assertEqual([(x["code"], x["basis"]) for x in f],
                         [("ORDER_VIOLATION", dict(before="isolate", after="power_off"))])

    def test_missing_before_event_is_finding(self):
        f = po.check_accept_after_restore(ev("accept"))["findings"]
        self.assertEqual(f[0]["code"], "MISSING_BEFORE")

    def test_unrelated_events_and_no_rules_give_no_finding(self):
        self.assertEqual(po.check_isolation_before_off(ev("save"))["findings"], [])
        self.assertEqual(po.check_sequence(ev("b", "a"), {})["findings"], [])

    def test_retention_conflicts_and_ungrounded(self):
        records = bundle()
        out = po.split_retention(records, ["REG-CTX"], ["REG-TMP"])
        self.assertEqual(out["findings"], [])
        out = po.split_retention(records, ["REG-X"], ["REG-CTX"])
        self.assertEqual(sorted(f["code"] for f in out["findings"]),
                         ["NON_RETAINED_HAS_RETENTION", "RETAINED_NOT_DECLARED"])
        out = po.split_retention(records, ["REG-CTX"], ["REG-CTX"])
        self.assertIn("RETENTION_CONFLICT", [f["code"] for f in out["findings"]])

    def test_in_flight_individual(self):
        r = po.in_flight_expectation(dict(drain="finish", abort=None, hold=""))
        self.assertEqual(r["items"], dict(drain="specified", abort="unknown", hold="unknown"))
        self.assertEqual(po.in_flight_expectation({})["status"], "unknown")

    def test_navigation_links_bidirectional_and_empty(self):
        links = power_view.navigation_links(register(contract()))
        for link in links["forward"]:
            self.assertIn(link["source"], links["backward"][link["target"]])
        c = contract()
        c["domains"] = []
        c["transitions"] = []
        self.assertEqual(power_view.navigation_links(register(c)), {})

    def test_viewer_does_not_reimplement_analysis(self):
        src = (Path(__file__).resolve().parents[2] / "viewer/features/contracts/power-contract.mjs").read_text(encoding="utf-8")
        for token in ("power_off", "isolation", "restore", "findCycle", "indegree", ".sort("):
            self.assertNotIn(token, src)
        self.assertIsNone(re.search(r"\bcycles?\s*=", src))


if __name__ == "__main__":
    unittest.main()
