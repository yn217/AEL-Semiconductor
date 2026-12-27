"""#354 / docs/47 section 7 and 9.5 acceptance tests on temporary fixtures (not product output).

Expected values are hand-derived from the fixture below, not copied from implementation output.
Order checks are in power_order, link derivation in power_view.
"""
import importlib
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import power_contract as pc
from power_exploration import register
import sys as _trace_sys
from pathlib import Path as _TracePath
_trace_sys.path.insert(0, str(_TracePath(__file__).resolve().parents[1]))
from unit.test_power_contract_exploration import contract, by_cat
import sys as _trace_sys
from pathlib import Path as _TracePath
_trace_sys.path.insert(0, str(_TracePath(__file__).resolve().parents[1]))
from unit.test_power_contract_model import bundle


def require(module, attr):
    try:
        mod = importlib.import_module(module)
    except ImportError as exc:
        raise AssertionError(f"not implemented: module {module} ({exc})")
    if not hasattr(mod, attr):
        raise AssertionError(f"not implemented: {module}.{attr}")
    return getattr(mod, attr)


def status_of(result, category):
    return sorted(c["status"] for c in by_cat(result)[category])


def status_by_id(result, cid):
    return [x for x in result["candidates"] if x["id"] == cid][0]["status"]


class PowerAcceptance(unittest.TestCase):
    # Hand oracle for contract(): 3 states + 1 transition = 4 state candidates; 1 request x 1 power-down
    # transition = 1; 1 wake x 1 reset = 1; 1 save x 1 write = 1; 1 restore x 1 accept = 1; 1 isolation x 1 output = 1.
    EXPECTED = {"state": 4, "request_x_power_down": 1, "wake_x_reset": 1, "save_x_write": 1,
                "restore_x_accept": 1, "isolation_x_boundary_output": 1}

    def test_47_AT_01_normal_and_boundary_vs_oracle(self):
        cats = by_cat(register(contract()))
        self.assertEqual({k: len(v) for k, v in cats.items()}, self.EXPECTED)
        c = contract()
        c["domains"][0]["operations"]["requests"] = ["req", "req2"]
        self.assertEqual(len(by_cat(register(c))["request_x_power_down"]), 2)
        c = contract()
        c["transitions"] = []
        c["domains"][0]["transitionRefs"] = []
        self.assertEqual(status_of(register(c), "request_x_power_down"), ["unknown"])

    def test_47_AT_02_missing_order_detected_with_basis(self):
        check = require("power_order", "check_sequence")
        good = check([dict(id="isolate"), dict(id="power_off")], dict(before=[("isolate", "power_off")]))
        self.assertEqual(good["findings"], [])
        bad = check([dict(id="power_off"), dict(id="isolate")], dict(before=[("isolate", "power_off")]))
        self.assertTrue(bad["findings"] and bad["findings"][0].get("basis"))

    def test_47_AT_03_unknown_unspecified_not_applicable_distinct(self):
        c = contract()
        del c["domains"][0]["operations"]["reset"]
        c["domains"][0]["operations"]["write"] = []
        c["exclusions"] = [dict(domainId="PD1", category="save_x_write", reason="no write port", anchorRefs=["A1"])]
        r = register(c)
        self.assertEqual(status_of(r, "wake_x_reset"), ["unknown"])
        self.assertEqual(status_of(r, "save_x_write"), ["not_applicable"])
        self.assertEqual(status_of(register(contract()), "wake_x_reset"), ["unexplored"])
        self.assertEqual(pc.unknown_facts(bundle()[2]),
                         [("clockPolicy", "unknown"), ("resetPolicy", "not_applicable")])

    def test_47_AT_04_gui_bidirectional_navigation(self):
        nav = require("power_view", "navigation_links")
        self.assertTrue(nav(register(contract())))

    def test_47_AT_05_stale_after_snapshot_or_profile_change(self):
        cid = by_cat(register(contract()))["wake_x_reset"][0]["id"]
        for snap, prof, expected in (("S1", "P1", "explored"), ("S2", "P1", "stale"), ("S1", "P2", "stale")):
            c = contract()
            c["explored"] = {cid: dict(snapshot="S1", profile="P1")}
            c["snapshot"], c["profile"] = snap, prof
            r = register(c)
            self.assertEqual(status_by_id(r, cid), expected)
            self.assertFalse(r["complete"])

    def test_PWR_D01_isolation_before_power_off(self):
        check = require("power_order", "check_isolation_before_off")
        self.assertEqual(check([dict(id="isolate"), dict(id="power_off")])["findings"], [])
        self.assertTrue(check([dict(id="power_off")])["findings"])

    def test_PWR_D02_no_accept_before_restore(self):
        check = require("power_order", "check_accept_after_restore")
        self.assertEqual(check([dict(id="restore"), dict(id="accept")])["findings"], [])
        self.assertTrue(check([dict(id="accept"), dict(id="restore")])["findings"])

    def test_PWR_D03_retained_and_non_retained_separated(self):
        split = require("power_order", "split_retention")
        out = split(bundle(), retained=["REG-CTX"], non_retained=["REG-TMP"])
        self.assertEqual(out["retained"], ["REG-CTX"])
        self.assertEqual(out["non_retained"], ["REG-TMP"])
        self.assertEqual(out["findings"], [])
        bad = split(bundle(), retained=["REG-CTX"], non_retained=["REG-CTX"])
        self.assertIn("RETENTION_CONFLICT", [f["code"] for f in bad["findings"]])
        bad = split(bundle(), retained=["REG-X"], non_retained=["REG-CTX"])
        self.assertEqual(sorted(f["code"] for f in bad["findings"]),
                         ["NON_RETAINED_HAS_RETENTION", "RETAINED_NOT_DECLARED"])

    def test_PWR_D04_in_flight_is_tbd_not_filled(self):
        status = require("power_order", "in_flight_expectation")
        self.assertEqual(status(dict(drain=None, abort=None, hold=None))["status"], "unknown")
        self.assertEqual(status(dict(drain="finish", abort=None, hold=None))["status"], "specified")
        self.assertEqual(status(dict(drain="finish", abort=None, hold=None))["items"]["abort"], "unknown")

    def test_PWR_D05_old_upf_evidence_stale(self):
        cid = by_cat(register(contract()))["restore_x_accept"][0]["id"]
        c = contract()
        c["explored"] = {cid: dict(snapshot="S1", profile="P1")}
        c["snapshot"] = "S1-upf-changed"
        self.assertEqual(status_by_id(register(c), cid), "stale")
        c["snapshot"] = "S1"
        self.assertEqual(status_by_id(register(c), cid), "explored")


if __name__ == "__main__":
    unittest.main()
