import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest

import soc_evaluation_fixture as fx

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT / "examples" / "soc_eval"


class SocFixtureHardening(unittest.TestCase):
    def test_inventory_and_isolated_controls(self):
        audit = fx.audit_fixture(FIX, ROOT)
        self.assertEqual(audit["status"], "verified_inventory")
        self.assertEqual(audit["profileStatus"], "unknown")
        result = fx.run_mutation_suite(FIX, ROOT)
        self.assertEqual(result["rtlExecution"], "not_run")
        self.assertTrue(result["sourcesUnchanged"])
        self.assertEqual(result["controlFindings"], [])
        self.assertEqual(len(result["results"]), 6)
        self.assertTrue(all(r["qualified"] for r in result["results"]))
        kinds = {r["mutationId"]: (r["staticFindings"], r["runtimeFailures"]) for r in result["results"]}
        self.assertIn("spec.expectation_missing", kinds["MUT-SPEC-GAP"][0])
        self.assertIn("credit.credit_leak", kinds["MUT-CREDIT-LEAK"][1])
        self.assertIn("order.ordering_violation", kinds["MUT-ORDER-VIOLATION"][1])

    def test_pinned_digest_and_context_mismatch(self):
        with TemporaryDirectory() as temp:
            copy = Path(temp) / "fixture"
            shutil.copytree(FIX, copy)
            manifest = json.loads((copy / "manifest.json").read_text("utf8"))
            key = next(iter(manifest["artifactDigests"]))
            manifest["artifactDigests"][key] = "sha256:bad"
            (copy / "manifest.json").write_text(json.dumps(manifest), encoding="utf8")
            self.assertEqual(fx.run_mutation_suite(copy, ROOT)["status"], "unknown")
        a = {"profileRefs": ["P"], "snapshotId": "S1"}
        self.assertEqual(fx.check_compatible(a, dict(a, snapshotId="S2"))["code"], "SNAPSHOT_MISMATCH")

    def test_evidence_cannot_overwrite_or_escape(self):
        with TemporaryDirectory() as temp:
            with self.assertRaises(ValueError):
                fx.store_evidence(temp, {"oracleId": "../escape"})
            fx.store_evidence(temp, {"oracleId": "ORC-1", "status": "not_run"})
            with self.assertRaises(FileExistsError):
                fx.store_evidence(temp, {"oracleId": "ORC-1", "status": "pass"})
