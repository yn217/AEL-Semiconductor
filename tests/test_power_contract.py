"""#351: docs/47 §9.2 power-sequence analysis rules on small provisional fixtures. Candidate contract."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import power_contract as pc


def spec(order, roles=pc.ROLES, **extra):
    events = [dict(id=r, role=r, anchorRef="ANC-" + r) for r in roles]
    return dict(snapshot="S1", profile="P1", events=events,
                order=[dict(before=a, after=b, anchorRef="ANC-%s-%s" % (a, b)) for a, b in order], **extra)


FULL = [("isolation", "save"), ("save", "clock_stop"), ("clock_stop", "power_off"), ("power_off", "power_good"),
        ("power_good", "restore"), ("restore", "reset"), ("reset", "accept_resume")]
FLIGHT = [dict(id="wr", expect="drain"), dict(id="rd", expect="abort"), dict(id="st", expect="retain")]


class PowerContract(unittest.TestCase):
    def test_full_order_is_determined_with_anchors(self):
        r = pc.analyze(spec(FULL, inFlight=FLIGHT))
        self.assertEqual(r["status"], "determined")
        self.assertEqual(len(r["constraints"]), 7)
        self.assertTrue(all("anchorRef" in c for c in r["constraints"]))
        self.assertEqual([f["expect"] for f in r["inFlight"]], ["drain", "abort", "retain"])

    def test_contradictory_order_is_a_cycle(self):
        r = pc.analyze(spec(FULL + [("accept_resume", "isolation")], inFlight=FLIGHT))
        self.assertEqual(r["status"], "conflict")
        self.assertEqual(len(r["cycles"]), 1)
        self.assertEqual(r["cycles"][0][0], r["cycles"][0][-1])

    def test_direct_two_node_cycle(self):
        r = pc.analyze(spec([("save", "restore"), ("restore", "save")], inFlight=FLIGHT))
        self.assertEqual(r["status"], "conflict")

    def test_missing_order_is_unknown_not_filled(self):
        r = pc.analyze(spec(FULL[:-1], inFlight=FLIGHT))
        self.assertEqual(r["status"], "unknown")
        self.assertEqual(len(r["constraints"]), 6)

    def test_no_stated_order_yields_no_constraints(self):
        r = pc.analyze(spec([], inFlight=FLIGHT))
        self.assertEqual((r["status"], r["constraints"]), ("unknown", []))

    def test_missing_role_listed(self):
        roles = [x for x in pc.ROLES if x != "restore"]
        r = pc.analyze(spec([("isolation", "save")], roles=roles, inFlight=FLIGHT))
        self.assertEqual(r["missingRoles"], ["restore"])
        self.assertEqual(r["status"], "unknown")

    def test_unresolved_ref_and_unknown_role(self):
        s = spec(FULL, inFlight=FLIGHT)
        s["order"].append(dict(before="ghost", after="save"))
        s["events"].append(dict(id="x", role="whatever"))
        s["order"].append(dict(before="x", after="save"))
        r = pc.analyze(s)
        self.assertEqual({f["code"] for f in r["findings"]}, {"UNRESOLVED_REF", "UNKNOWN_ROLE"})
        self.assertEqual(r["status"], "unknown")

    def test_in_flight_undeclared_is_unknown(self):
        r = pc.analyze(spec(FULL, inFlight=[dict(id="wr"), dict(id="rd", expect="flush")]))
        self.assertEqual([f["expect"] for f in r["inFlight"]], ["unknown", "unknown"])
        self.assertEqual(r["status"], "unknown")
        self.assertEqual(pc.analyze(spec(FULL))["status"], "unknown")

    def test_upf_and_measured_stay_separate_and_stale_on_change(self):
        ev = dict(upf=[dict(id="u1", snapshot="S1", profile="P1")],
                  measured=[dict(id="m1", snapshot="S0", profile="P1"), dict(id="m2", snapshot="S1", profile="P2")])
        r = pc.analyze(spec(FULL, inFlight=FLIGHT, evidence=ev))
        self.assertEqual([e["status"] for e in r["evidence"]["upf"]], ["current"])
        self.assertEqual([e["status"] for e in r["evidence"]["measured"]], ["stale", "stale"])
        self.assertEqual(r["status"], "determined")


if __name__ == "__main__":
    unittest.main()
