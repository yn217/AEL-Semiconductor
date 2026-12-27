"""#339 independent docs/44 acceptance expectations on an isolated fixture."""
import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import configuration_contract as cfg
import configuration_exploration as explore
import variant_diff

FIXTURE = json.loads((ROOT / "tests/fixtures/configuration_acceptance_339.json").read_text(encoding="utf-8"))
PARAMS = {"DEPTH": {"type": "UInt", "minimum": 1, "maximum": 16, "default": 8},
          "PTR_W": {"type": "UInt", "derivedExpr": "max(1, clog2(DEPTH))"}}


class ConfigurationAcceptance(unittest.TestCase):
    def test_at01_d01_d02_d03_boundary_oracle(self):
        for case in FIXTURE["depthCases"]:
            with self.subTest(depth=case["depth"]):
                result = cfg.resolve(PARAMS, {"DEPTH": case["depth"]}, **FIXTURE["scope"])
                self.assertEqual(result["status"], case["status"])
                if case["pointerWidth"] is not None:
                    self.assertEqual(result["parameters"]["PTR_W"]["value"], case["pointerWidth"])
                else:
                    self.assertNotEqual(result["parameters"]["PTR_W"]["legalStatus"], "legal")

    def test_at02_injected_constraints_and_missing_basis(self):
        rules = [dict(predicateText="DEPTH <= 4", reason="upper limit"),
                 dict(predicateText="DEPTH >= 8", reason="lower limit")]
        result = cfg.resolve(PARAMS, {"DEPTH": 6}, rules)
        self.assertEqual(result["status"], "illegal")
        self.assertEqual([(f["reason"], f["legalStatus"]) for f in cfg.findings(result)],
                         [("upper limit", "illegal"), ("lower limit", "illegal")])
        self.assertEqual(cfg.resolve(PARAMS, {"DEPTH": 3}, [dict(predicateText="MISSING > 0")])["status"], "unknown")

    def test_at03_d04_undefined_unexplored_and_inapplicable(self):
        result = cfg.resolve({"X": {"type": "UInt"}})
        self.assertEqual(result["parameters"]["X"]["legalStatus"], "unknown")
        self.assertNotIn("value", result["parameters"]["X"])
        params = [dict(id="DEPTH", legalDomain=dict(min=1, max=2), defaultValue=1)]
        candidates = {c["kind"]: c for c in explore.explore(params)["candidates"]}
        self.assertEqual((candidates["min"]["legalStatus"], candidates["min"]["explorationStatus"]),
                         ("legal", "unexplored"))
        self.assertEqual(candidates["non_power_of_two"]["explorationStatus"], "not_applicable")
        self.assertEqual(candidates["non_power_of_two"]["notApplicableReason"], "no_non_power_of_two_in_domain")
        self.assertEqual(candidates["min"]["evidenceStatus"], "none")

    def test_d05_cycle_diagnosed_without_values(self):
        params = {"A": {"type": "UInt", "derivedExpr": "B+1"},
                  "B": {"type": "UInt", "derivedExpr": "A+1"}}
        result = cfg.resolve(params)
        self.assertEqual(result["order"]["status"], "cycle")
        self.assertEqual(result["order"]["cycle"], ["A", "B", "A"])
        self.assertEqual(result["status"], "unknown")
        self.assertTrue(all("value" not in p for p in result["parameters"].values()))
        params["B"] = {"type": "UInt", "default": 1}
        self.assertEqual(cfg.resolve(params)["status"], "legal")

    def test_at05_evidence_scope_and_configuration_identity(self):
        result = cfg.resolve(PARAMS, profile="P1", snapshot="S1")
        self.assertTrue(cfg.is_current(result, "P1", "S1"))
        self.assertFalse(cfg.is_current(result, "P2", "S1"))
        self.assertFalse(cfg.is_current(result, "P1", "S2"))
        evidence = [dict(id="E1", profile="P1", configDigest="D1", result="pass"),
                    dict(id="E2", profile="P1", configDigest="D0", result="pass")]
        split = variant_diff.split_evidence("P1", dict(configDigest="D1"), evidence)
        self.assertEqual([e["id"] for e in split["current"]], ["E1"])
        self.assertEqual([e["id"] for e in split["stale"]], ["E2"])

    def test_at04_explicit_anchor_navigation(self):
        proc = subprocess.run(["node", str(ROOT / "tests/configuration_navigation_339.test.mjs")],
                              cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
