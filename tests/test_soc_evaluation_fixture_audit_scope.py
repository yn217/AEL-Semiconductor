import tests  # checkout bootstrap
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest

import soc_evaluation_fixture as fx

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "examples/soc_eval"


class FixtureAuditScope(unittest.TestCase):
    def test_copy_is_audited_instead_of_original(self):
        with TemporaryDirectory() as temp:
            root = Path(temp) / "fixture"
            shutil.copytree(FIXTURE, root)
            self.assertEqual(fx.audit_fixture(root, ROOT)["status"], "verified_inventory")
            bridge = root / "specs/bridge-contract.md"
            bridge.write_text(bridge.read_text(encoding="utf8") + "\nchanged\n", encoding="utf8")
            (root / "evidence/unlisted.json").write_text("{}", encoding="utf8")
            audit = fx.audit_fixture(root, ROOT)
            codes = {f["code"] for f in audit["findings"]}
            self.assertEqual(audit["status"], "invalid")
            self.assertTrue({"ARTIFACT_DIGEST_MISMATCH", "ARTIFACT_UNLISTED"} <= codes)
            self.assertEqual(fx.run_mutation_suite(root, ROOT)["status"], "unknown")

    def test_missing_layout_and_path_escape_are_not_verified(self):
        with TemporaryDirectory() as temp:
            root = Path(temp) / "fixture"
            shutil.copytree(FIXTURE, root)
            shutil.rmtree(root / "diagram")
            manifest = json.loads((root / "manifest.json").read_text(encoding="utf8"))
            manifest["artifactDigests"]["../outside"] = "sha256:bad"
            (root / "manifest.json").write_text(json.dumps(manifest), encoding="utf8")
            codes = {f["code"] for f in fx.audit_fixture(root, ROOT)["findings"]}
            self.assertTrue({"LAYOUT_MISSING", "ARTIFACT_OUTSIDE_REPOSITORY"} <= codes)

    def test_unknown_events_do_not_become_clean_controls(self):
        artifacts = fx.load_artifacts(FIXTURE)
        self.assertEqual(fx.detect_findings(artifacts), [])
        for name, event in (("credit-events.json", {"vc": "0", "op": "typo"}),
                            ("order-events.json", {"id": "1", "tag": "a", "op": "typo"})):
            ref = fx.BASELINE_DIR + "/" + name
            body = json.loads(artifacts[ref])
            body["events"] = [event]
            changed = dict(artifacts, **{ref: json.dumps(body)})
            self.assertIsNone(fx.detect_findings(changed))

    def test_bad_context_and_scale_do_not_claim_execution(self):
        self.assertEqual(fx.check_compatible({"profileRefs": [{}]}, {"profileRefs": ["P"]})["status"], "unknown")
        self.assertEqual(fx.check_compatible({"profileRefs": ["P"], "snapshotId": "S1"},
                                             {"profileRefs": ["P"], "snapshotId": "S2"})["status"], "rejected")
        measured = fx.scale_record({"fixtureId": "soc", "artifactDigests": {}, "oracleRefs": [], "mutationRefs": []},
                                   {"ipBindings": [{"definitionRef": "fifo"}, {"definitionRef": "fifo"}]})
        self.assertEqual((measured["instanceCount"], measured["definitionCount"], measured["performanceStatus"]),
                         (2, 1, "not_run"))
