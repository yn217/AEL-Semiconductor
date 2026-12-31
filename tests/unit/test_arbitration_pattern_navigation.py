import unittest

from sael.analysis.arbitration_acceptance_navigation import build_navigation
from sael.core.arbitration_contract import locate, locate_from_anchor


class ArbitrationPatternNavigationTest(unittest.TestCase):
    def test_scoped_patterns_are_reversible_and_stale_patterns_are_excluded(self):
        records = [
            dict(id="REQ-1", kind="Requirement", profiles=["P"]),
            dict(id="VP-1", kind="VerificationPattern", profiles=["P"], requirements=["REQ-1"]),
            dict(id="VP-OLD", kind="VerificationPattern", profiles=["P"], requirements=["REQ-1"], snapshotId="old"),
        ]
        nav = build_navigation({"ARB-D01": "REQ-1"}, records, profile="P", snapshot="S")
        result = locate(dict(rule="ARB-D01"), nav, "S", "P")
        self.assertEqual(result["pattern_anchor"], "VP-1")
        self.assertEqual(locate_from_anchor("VP-1", nav, "S", "P")["rule"], "ARB-D01")
        self.assertIsNone(locate_from_anchor("VP-1", nav, "other", "P"))
        self.assertIsNone(locate(dict(rule="ARB-D01"), nav, "S", "other")["pattern_anchor"])

    def test_shared_pattern_requires_rule_selection(self):
        records = [dict(id="R", kind="Requirement", profiles=["P"]),
                   dict(id="V", kind="VerificationPattern", profiles=["P"], requirements=["R"])]
        nav = build_navigation({"ARB-D01": "R", "ARB-D02": "R"}, records, profile="P", snapshot="S")
        self.assertIsNone(locate_from_anchor("V", nav, "S", "P"))
