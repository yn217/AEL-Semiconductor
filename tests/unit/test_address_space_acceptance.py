"""50-AT and ADDR-D acceptance oracles, based on docs/50 §9.5."""
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from sael.core.address_space import analyze_space, check_access, evaluate_evidence


def region(name, base, size, **fields):
    return dict(id=name, base=base, size=size, decodeCondition="always",
                permissions=["read"], **fields)


def analyze(*regions, bits=16, **fields):
    return analyze_space(dict(addressBits=bits, unit="byte", regions=list(regions), **fields), "S", "P")


class AddressAcceptance(unittest.TestCase):
    def test_d01_d02_and_at01_at02_collision_injection(self):
        a = region("A", 0x1000, 0x100)
        adjacent = analyze(a, region("B", 0x1100, 0x100))
        collision = analyze(a, region("B", 0x1080, 0x100))
        self.assertEqual(adjacent["overlaps"], [])
        self.assertEqual([(o["start"], o["end"]) for o in collision["overlaps"]], [(0x1080, 0x1100)])

    def test_d03_crossing_and_control(self):
        a = analyze(region("A", 0x1000, 0x100), region("B", 0x1100, 0x100))
        probe = dict(address=0x10ff, lengthBytes=2, operation="read")
        self.assertEqual(check_access(a, probe)["result"], "crossing")
        self.assertEqual(check_access(a, dict(probe, address=0x10fe))["result"], "hit")

    def test_d04_alias_and_unintended_overlap(self):
        a = region("A", 0x1000, 0x100)
        b = region("B", 0x1000, 0x100, aliasRef="A")
        self.assertEqual(analyze(a, b)["overlaps"][0]["kind"], "alias")
        self.assertEqual(analyze(a, region("B", 0x1000, 0x100))["overlaps"][0]["kind"], "overlap")

    def test_d05_limit_and_overflow(self):
        self.assertEqual(analyze(region("A", 0xff00, 0x100))["regions"][0]["status"], "ok")
        self.assertEqual(analyze(region("A", 0xff00, 0x101))["regions"][0]["status"], "invalid")

    def test_at03_missing_priority_does_not_select_winner(self):
        a = analyze(region("A", 0, 16), region("B", 8, 16))
        self.assertEqual(a["overlaps"][0]["decodeWinner"], "unknown")
        self.assertEqual(check_access(a, dict(address=8, lengthBytes=1, operation="read"))["result"], "unknown")

    def test_at04_viewer_navigation_and_stale_return(self):
        subprocess.run(["node", "tests/address-space-navigation.test.mjs"], cwd=ROOT, check=True)

    def test_at05_snapshot_and_profile_invalidation(self):
        evidence = dict(snapshot="S", profile="P")
        self.assertEqual(evaluate_evidence(evidence, "S", "P")["state"], "current")
        for snapshot, profile in (("S2", "P"), ("S", "P2")):
            self.assertEqual(evaluate_evidence(evidence, snapshot, profile)["state"], "stale")
        self.assertEqual(evaluate_evidence(evidence, None, "P")["state"], "unknown")
