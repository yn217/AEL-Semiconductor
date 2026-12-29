"""Register and import a real structural receipt in an isolated L2 project."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import model_loader
from sael.verification.mshr_workbench import _fixture_checks, inspect_mshr, receipt_bytes


class MshrVersionedEvidenceTest(unittest.TestCase):
    def test_structural_checks_detect_guard_changes(self):
        project = ROOT / "examples/l2_mshr"
        sources = {key: (project / path).read_text(encoding="utf8") for key, path in (
            ("ART-RTL-REQ", "rtl/l2_mshr_req_ctrl.sv"),
            ("ART-RTL-TBL", "rtl/l2_mshr_table.sv"),
            ("ART-RTL-RESP", "rtl/l2_mshr_resp_ctrl.sv"),
        )}
        self.assertTrue(all(all(checks.values()) for checks in _fixture_checks(sources).values()))
        for old, new, check in (
            ("nwait[hit_entry] < C_W'(WAITERS)", "nwait[hit_entry] <= C_W'(WAITERS)", "merge_with_waiter_space"),
            ("wire can_merge = hit", "wire can_merge = free_any && hit", "merge_with_waiter_space"),
        ):
            changed = dict(sources, **{"ART-RTL-REQ": sources["ART-RTL-REQ"].replace(old, new)})
            self.assertFalse(_fixture_checks(changed)["FX-06"][check])
        changed = dict(sources, **{"ART-RTL-TBL": sources["ART-RTL-TBL"].replace(
            "st[e] <= 2'd0;", "st[e] <= 2'd1;")})
        self.assertFalse(_fixture_checks(changed)["FX-05"]["last_response_free"])

    def test_imported_receipt_is_current_and_does_not_claim_execution(self):
        with TemporaryDirectory() as folder:
            project = shutil.copytree(ROOT / "examples/l2_mshr", Path(folder) / "project",
                                     ignore=shutil.ignore_patterns(".sael-cache", ".sael-workbench"))
            config = project / "sael.project.yaml"
            data = json.loads(config.read_text(encoding="utf8"))
            data["profiles"].append(dict(data["profiles"][0], id="alt"))
            config.write_text(json.dumps(data), encoding="utf8")
            receipt = inspect_mshr(model_loader.load(project))
            self.assertEqual({k: v["status"] for k, v in receipt["fixtureChecks"].items()},
                             {"FX-05": "pass", "FX-06": "pass"})
            raw = receipt_bytes(receipt)
            (project / "verif/structural-inspection.log").write_bytes(raw)
            artifact = dict(schemaVersion=1, kind="Artifact", id="ART-STRUCTURAL-INSPECTION",
                            title="L2 MSHR structural inspection", revision=1, lifecycle="draft", owner="fixture",
                            artifactKind="log", path="verif/structural-inspection.log",
                            contentHash=hashlib.sha256(raw).hexdigest(), profiles=["default"])
            (project / ".sael/artifacts/ART-STRUCTURAL-INSPECTION.json").write_text(
                json.dumps(artifact), encoding="utf8")
            manifest = Path(folder) / "manifest.json"

            def cli(*args):
                return subprocess.run([sys.executable, "-B", str(ROOT / "sael.py"), "--project", str(project),
                                       "--format", "json", "evidence", *args], cwd=ROOT,
                                      capture_output=True, text=True, encoding="utf8", timeout=120)

            result = cli("mshr-manifest", "--artifact", artifact["id"], "--run", "MSHR-STRUCTURAL",
                         "--started-at", "2026-01-01T00:00:00Z", "--ended-at", "2026-01-01T00:00:01Z",
                         "--output", str(manifest))
            self.assertEqual(result.returncode, 0, result.stdout[:1500] + result.stderr)
            run = json.loads(manifest.read_text(encoding="utf8"))
            self.assertEqual({r["status"] for r in run["results"]}, {"inconclusive"})
            result = cli("import", str(manifest))
            self.assertEqual(result.returncode, 0, result.stdout[:1500] + result.stderr)
            model = model_loader.load(project)
            self.assertEqual(model.runs[run["id"]], "current")
            self.assertNotEqual(model.execution.get("REQ-MSHR-003"), "pass")
            for name, overrides in (("OLD", {"inputs": dict(run["inputs"], rtlDigest="f" * 64)}),
                                    ("ALT", {"profileId": "alt"}),
                                    ("DEMO", {"provenance": "synthetic"})):
                copy = dict(run, id="EV-" + name, runId=name, **overrides)
                (project / ".sael/evidence" / (name + ".json")).write_text(json.dumps(copy), encoding="utf8")
            model = model_loader.load(project)
            self.assertEqual([model.runs["EV-" + name] for name in ("OLD", "ALT", "DEMO")],
                             ["stale", "other_profile", "demo"])
            self.assertNotEqual(model.execution.get("REQ-MSHR-003"), "pass")
