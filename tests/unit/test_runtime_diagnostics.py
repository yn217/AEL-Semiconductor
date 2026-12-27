import errno
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from sael.cli import main as cli
from sael.cli import runtime_diagnostics as runtime
from sael.server import app


class RuntimeDiagnosticsTests(unittest.TestCase):
    def test_doctor_works_without_site_packages(self):
        root = Path(__file__).resolve().parents[2]
        result = subprocess.run([sys.executable, "-B", "-S", str(root / "sael.py"),
                                 "--format", "json", "doctor"], capture_output=True, text=True)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertFalse(json.loads(result.stdout)["available"])

    def test_doctor_reports_import_failure_without_project(self):
        with patch.object(runtime.metadata, "version", return_value="1"), \
             patch.object(runtime, "import_module", side_effect=ImportError("native dependency missing")), \
             patch.object(cli, "project_dir", side_effect=AssertionError("unexpected project lookup")):
            result, code = cli.execute(cli.parse(["doctor"]))
        self.assertEqual(code, 1)
        self.assertFalse(result["available"])
        self.assertEqual(len(result["dependencies"]), len(runtime.DEPENDENCIES))
        self.assertTrue(all(d["state"] == "unavailable" for d in result["dependencies"]))

    def test_doctor_reports_successful_imports(self):
        with patch.object(runtime.metadata, "version", return_value="1"), \
             patch.object(runtime, "import_module"):
            result, code = cli.execute(cli.parse(["doctor"]))
        self.assertEqual(code, 0)
        self.assertTrue(result["available"])
        self.assertTrue(all(d["state"] == "imported" for d in result["dependencies"]))

    def test_port_conflict_explains_recovery(self):
        with patch.object(cli, "project_dir", return_value=Path("fixture")), \
             patch.object(runtime, "diagnose", return_value={"dependencies": []}), \
             patch.object(app, "run", side_effect=OSError(errno.EADDRINUSE, "occupied")):
            with self.assertRaisesRegex(ValueError, r"Port 8765.*--port 0"):
                cli.execute(cli.parse(["serve", "--no-open"]))

    def test_automatic_port_is_forwarded(self):
        with patch.object(cli, "project_dir", return_value=Path("fixture")), \
             patch.object(runtime, "diagnose", return_value={"dependencies": []}), \
             patch.object(app, "run") as run:
            cli.execute(cli.parse(["serve", "--no-open", "--port", "0"]))
        self.assertEqual(run.call_args.args[1], 0)
