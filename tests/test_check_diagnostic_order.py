"""EXT-145 (#263): check diagnostics keep the fixed order of docs/20 and report a pinned engine version, identically
across runs with different hash seeds. Reuses the base CLI; nothing is sent anywhere."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ENGINE = dict(id="sael-check", version="1", determinismClass="pure_deterministic")


def sort_key(d):
    return (d["severity"], d["ruleId"], d["entityId"], d.get("artifactId", ""), tuple(d.get("span", {}).values()), d["message"])


class DiagnosticOrder(unittest.TestCase):
    def test_span_insertion_order_does_not_change_sort_key(self):
        sys.path.insert(0, str(ROOT))
        import model_loader
        base = dict(severity="error", ruleId="REF-001", entityId="E", message="missing")
        a = dict(base, span={"startLine": 2, "endLine": 3})
        b = dict(base, span={"endLine": 3, "startLine": 2})
        self.assertEqual(model_loader.diagnostic_sort_key(a), model_loader.diagnostic_sort_key(b))

    def run_cli(self, project, seed, *args):
        env = dict(os.environ, PYTHONHASHSEED=str(seed), OPENAI_API_KEY="", ANTHROPIC_API_KEY="")
        done = subprocess.run([sys.executable, str(ROOT / "sael.py"), "--project", str(project), "--format", "json", "check", *args],
                              capture_output=True, text=True, encoding="utf-8", timeout=180, env=env, cwd=project.parent)
        return done.returncode, done.stdout, json.loads(done.stdout)

    def test_order_exit_and_engine_version_are_stable_across_seeds(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name, drift in (("clean", False), ("drifted", True)):
                project = Path(tmp) / name
                shutil.copytree(ROOT / "examples" / "sync_fifo", project, ignore=shutil.ignore_patterns(".sael-cache"))
                if drift:
                    spec = project / "specs" / "fifo.md"
                    spec.write_text(spec.read_text(encoding="utf-8").replace("Full", "Fully", 1), encoding="utf-8")
                runs = [self.run_cli(project, seed) for seed in (0, 1, 12345)]
                self.assertEqual(len({(code, text) for code, text, _ in runs}), 1, name)
                _, _, data = runs[0]
                ds = data["diagnostics"]
                self.assertTrue(ds, name)
                self.assertEqual(ds, sorted(ds, key=sort_key), name)
                self.assertEqual(len({json.dumps(d, sort_keys=True) for d in ds}), len(ds), "duplicate diagnostic")
                self.assertEqual(data["checkEngine"], ENGINE)
                self.assertEqual(data["schemaVersion"], 1)
                strict, again = self.run_cli(project, 7, "--strict"), self.run_cli(project, 8, "--strict")
                self.assertEqual([sort_key(d) for d in strict[2]["diagnostics"]], [sort_key(d) for d in ds], name)
                self.assertEqual(strict[:2], again[:2], name)


if __name__ == "__main__":
    unittest.main()
