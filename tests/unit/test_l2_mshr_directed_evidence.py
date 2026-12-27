"""Import actual directed RTL results into an isolated L2 Workbench project."""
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
from rtl.test_l2_mshr_rtl import run_smoke


@unittest.skipUnless(shutil.which("verilator"), "Verilator is required for the RTL run")
class DirectedEvidenceTest(unittest.TestCase):
    def test_rtl_results_import_as_partial_then_complete(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp) / "project"
            shutil.copytree(ROOT / "examples/l2_mshr", root)
            # Match the LF source bytes used by the simulator and .gitattributes.
            for glob in ("specs/*.md", "rtl/*.sv", "verif/*.sv"):
                for source in root.glob(glob):
                    source.write_bytes(source.read_bytes().replace(b"\r\n", b"\n"))
            timestamp = lambda: datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
            started = timestamp()
            with TemporaryDirectory() as build:
                code, output = run_smoke(build, tb=root / "verif/l2_mshr_merge_boundaries_tb.sv",
                                         top="l2_mshr_merge_boundaries_tb")
            ended = timestamp()
            self.assertEqual(code, 0, output)
            checks = re.findall(r"^CHECK (VP-MSHR-\d+) (CP-\d+) (PASS)$", output, re.M)
            self.assertEqual(checks, [(f"VP-MSHR-{n}", "CP-01", "PASS") for n in ("02", "03", "09")])
            log = output.encode("utf8")
            (root / "verif/directed-merge.log").write_bytes(log)
            artifact = dict(schemaVersion=1, kind="Artifact", id="ART-DIRECTED-MERGE", title="Directed merge RTL log",
                            revision=1, lifecycle="draft", owner="fixture", artifactKind="log",
                            path="verif/directed-merge.log", contentHash=sha256(log).hexdigest(), profiles=["default"])
            (root / ".sael/artifacts/ART-DIRECTED-MERGE.json").write_text(json.dumps(artifact), encoding="utf8")
            inputs = evidence.input_digests(model_loader.load(root))
            command = ["python", "-B", "-m", "unittest", "discover", "-s", "tests", "-p",
                       "test_l2_mshr_directed_evidence.py", "-v"]
            inputs["commandDigest"] = sha256(json.dumps(command, separators=(",", ":")).encode()).hexdigest()
            tool = subprocess.run(["verilator", "--version"], capture_output=True, text=True, check=True).stdout.strip()

            def publish(name, selected):
                run = dict(schemaVersion=1, kind="EvidenceRun", id="EV-" + name, runId="directed-" + name,
                           revision=1, title=name, owner="fixture", lifecycle="draft", profileId="default",
                           tool=dict(name="Verilator", version=tool), seed=0, startedAt=started, endedAt=ended,
                           provenance="imported", artifacts=[artifact["id"]], inputs=inputs,
                           results=[dict(patternId=vp, checkpointId=cp, artifactId=artifact["id"],
                                         status="pass", reason="Directed RTL check passed") for vp, cp, _ in selected])
                manifest = Path(tmp) / (name + ".json")
                manifest.write_text(json.dumps(run), encoding="utf8")
                result = subprocess.run([sys.executable, str(ROOT / "sael.py"), "--project", str(root),
                                         "--format", "json", "evidence", "import", str(manifest)],
                                        capture_output=True, text=True, encoding="utf8", timeout=120)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

            publish("PARTIAL", checks[:1])
            self.assertEqual(model_loader.load(root).execution["REQ-MSHR-003"], "incomplete")
            # Test the complete run independently of the earlier partial run;
            # concurrent current runs have their own conflict semantics.
            partial = sha256(b"directed-PARTIAL").hexdigest() + ".json"
            (root / ".sael/evidence" / partial).unlink()
            publish("COMPLETE", checks)
            model = model_loader.load(root)
            self.assertEqual(model.runs["EV-COMPLETE"], "current")
            self.assertEqual(model.execution["REQ-MSHR-003"], "pass")
