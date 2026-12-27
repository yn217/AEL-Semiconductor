"""Import actual NoC smoke results into an isolated, versioned Workbench project."""
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import evidence
import model_loader
import sys as _test_sys
from pathlib import Path as _TestPath
_test_sys.path.insert(0, str(_TestPath(__file__).resolve().parents[2] / "tests"))
from rtl.test_noc_credit_rtl import run_smoke

# Each counter is asserted by the smoke bench before it prints PASS.
CHECKS = {"01": "reset_mid", "02": "exhaust", "03": "zero_return", "04": "same_vc",
          "05": "cross_vc", "06": "hold_contest", "07": "owner_wait", "08": "tail_stall",
          "09": "next_after_tail", "10": "single_contest", "11": "violations"}


@unittest.skipUnless(shutil.which("verilator"), "Verilator is required for the RTL run")
class NocDirectedEvidenceTest(unittest.TestCase):
    def test_rtl_results_import_and_exclude_noncurrent_runs(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp) / "project"
            shutil.copytree(ROOT / "examples/noc_credit", root)
            # NoC source anchors use CRLF bytes, as specified in .gitattributes.
            config = root / "sael.project.yaml"
            cfg = json.loads(config.read_text(encoding="utf8"))
            cfg["profiles"].append(dict(cfg["profiles"][0], id="alt"))
            config.write_text(json.dumps(cfg), encoding="utf8")
            stamp = lambda: datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
            started = stamp()
            with TemporaryDirectory() as build:
                code, output = run_smoke(build)
            ended = stamp()
            self.assertEqual(code, 0, output)
            self.assertIn("PASS", output)
            summary = re.search(r"SUMMARY (.*) errors=0", output)
            self.assertIsNotNone(summary, output)
            counts = {k: int(v) for k, v in re.findall(r"(\w+)=(\d+)", summary.group(1))}
            for name in CHECKS.values():
                self.assertGreater(counts[name], 0, name)
            self.assertEqual(counts["violations"], 1)
            log = output.encode("utf8")
            (root / "verif/smoke-result.log").write_bytes(log)
            artifact = dict(schemaVersion=1, kind="Artifact", id="ART-SMOKE", title="NoC RTL smoke log",
                            revision=1, lifecycle="draft", owner="fixture", artifactKind="log",
                            path="verif/smoke-result.log", contentHash=sha256(log).hexdigest(), profiles=["default"])
            (root / ".sael/artifacts/ART-SMOKE.json").write_text(json.dumps(artifact), encoding="utf8")
            inputs = evidence.input_digests(model_loader.load(root))
            command = ["python", "-B", "-m", "unittest", "discover", "-s", "tests", "-p",
                       "test_noc_credit_directed_evidence.py", "-v"]
            inputs["commandDigest"] = sha256(json.dumps(command, separators=(",", ":")).encode()).hexdigest()
            tool = subprocess.run(["verilator", "--version"], capture_output=True, text=True, check=True).stdout.strip()

            def record(name, ids, **over):
                run = dict(schemaVersion=1, kind="EvidenceRun", id="EV-" + name, runId="noc-" + name,
                           revision=1, title=name, owner="fixture", lifecycle="draft", profileId="default",
                           tool=dict(name="Verilator", version=tool), seed=0, startedAt=started, endedAt=ended,
                           provenance="imported", artifacts=[artifact["id"]], inputs=inputs,
                           results=[dict(patternId="VP-NOC-" + n, checkpointId="CP-01", artifactId=artifact["id"],
                                         status="pass", reason="RTL smoke counter checked") for n in ids])
                run.update(over)
                return run

            def publish(run):
                manifest = Path(tmp) / "manifest.json"
                manifest.write_text(json.dumps(run), encoding="utf8")
                result = subprocess.run([sys.executable, str(ROOT / "sael.py"), "--project", str(root),
                                         "--format", "json", "evidence", "import", str(manifest)],
                                        capture_output=True, text=True, encoding="utf8", timeout=120)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

            publish(record("PARTIAL", ["02", "03", "04"]))
            self.assertEqual(model_loader.load(root).execution["REQ-NOC-002"], "incomplete")
            (root / ".sael/evidence" / (sha256(b"noc-PARTIAL").hexdigest() + ".json")).unlink()
            publish(record("COMPLETE", CHECKS))
            model = model_loader.load(root)
            for req in ("REQ-NOC-002", "REQ-NOC-005"):
                self.assertEqual(model.execution[req], "pass")
            folder = root / ".sael/evidence"
            for run in (record("OLD", ["02"], inputs=dict(inputs, rtlDigest="f" * 64)),
                        record("ALT", ["02"], profileId="alt"), record("DEMO", ["02"], provenance="synthetic")):
                (folder / (run["id"] + ".json")).write_text(json.dumps(run), encoding="utf8")
            model = model_loader.load(root)
            self.assertEqual(model.execution["REQ-NOC-002"], "pass")
            self.assertEqual(model.runs["EV-OLD"], "stale")
            self.assertEqual(model.runs["EV-ALT"], "other_profile")
            self.assertEqual(model.runs["EV-DEMO"], "demo")
