"""47-AT and PWR-D acceptance on a provisional, isolated power fixture."""
import sys
import subprocess
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import power_contract as power

S, P = "S1", "P1"
# Explicit fixture intent, not a universal power sequencing policy.
ORDER = [("isolate", "off"), ("save", "off"), ("stop", "off"), ("off", "good"),
         ("good", "restore"), ("restore", "reset"), ("reset", "resume")]
ROLES = dict(isolate="isolation", save="save", stop="clock_stop", off="power_off",
             good="power_good", restore="restore", reset="reset", resume="accept_resume")


def fixture(edges=ORDER, flights=None, evidence=None):
    return dict(snapshot=S, profile=P,
                events=[dict(id=k, role=v) for k, v in ROLES.items()],
                order=[dict(before=a, after=b, anchorRef="ANC-" + a.upper()) for a, b in edges],
                inFlight=flights if flights is not None else [dict(id="WR", expect="drain")],
                evidence=evidence or {})


class PowerAcceptance(unittest.TestCase):
    def test_47_at_01_and_pwr_d01(self):
        self.assertEqual(power.analyze(fixture())["status"], "determined")
        missing = power.analyze(fixture([edge for edge in ORDER if edge != ("isolate", "off")]))
        self.assertEqual(missing["status"], "unknown")
        self.assertIn("isolation", missing["unorderedRoles"])

    def test_47_at_02_and_pwr_d02(self):
        conflict = power.analyze(fixture(ORDER + [("resume", "restore")]))
        self.assertEqual(conflict["status"], "conflict")
        self.assertTrue(conflict["cycles"])
        self.assertTrue(all("anchorRef" in edge for edge in conflict["constraints"]))

    def test_47_at_03_and_pwr_d03_d04(self):
        flights = [dict(id="A", expect="retain"), dict(id="B", expect="abort"), dict(id="C")]
        result = power.analyze(fixture(flights=flights))
        self.assertEqual([f["expect"] for f in result["inFlight"]], ["retain", "abort", "unknown"])
        self.assertEqual(result["status"], "unknown")
        self.assertEqual(power.unknown_facts(dict(clockPolicy=dict(status="not_applicable"))),
                         [("clockPolicy", "not_applicable")])

    def test_47_at_05_and_pwr_d05(self):
        evidence = dict(upf=[dict(id="U1", snapshot=S, profile=P), dict(id="U0", snapshot="old", profile=P)],
                        measured=[dict(id="M0", snapshot=S, profile="other")])
        result = power.analyze(fixture(evidence=evidence))["evidence"]
        self.assertEqual([e["status"] for e in result["upf"]], ["current", "stale"])
        self.assertEqual([e["status"] for e in result["measured"]], ["stale"])

    def test_47_at_04_view_navigation_callbacks(self):
        root = Path(__file__).resolve().parents[2]
        subprocess.run(["node", str(root / "tests/fixtures/power_navigation_354.mjs")], check=True)


if __name__ == "__main__":
    unittest.main()
