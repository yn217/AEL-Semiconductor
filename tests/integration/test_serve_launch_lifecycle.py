"""Exercise the public launcher with an isolated project and a real HTTP socket."""
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
import unittest
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[2]


class ServeLaunchLifecycleTest(unittest.TestCase):
    def test_health_occupied_port_and_restart(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            project = root / "fifo"
            shutil.copytree(ROOT / "examples/sync_fifo", project,
                            ignore=shutil.ignore_patterns(".sael-cache", ".sael-workbench"))
            log = root / "server.log"
            command = [sys.executable, str(ROOT / "serve.py"), "--project", str(project), "--port"]
            process = None

            def start(port):
                nonlocal process
                log.write_text("", encoding="utf-8")
                with log.open("ab") as output:
                    process = subprocess.Popen(command + [str(port)], cwd=ROOT, stdout=output,
                                               stderr=subprocess.STDOUT)
                deadline = time.monotonic() + 30
                while time.monotonic() < deadline:
                    if process.poll() is not None:
                        self.fail("Launcher exited: " + log.read_text(encoding="utf-8", errors="replace"))
                    match = re.search(r"http://127\.0\.0\.1:(\d+)/", log.read_text(encoding="utf-8", errors="replace"))
                    if match:
                        address = "http://127.0.0.1:" + match.group(1)
                        with urlopen(address + "/api/status", timeout=5) as response:
                            status = json.load(response)
                        self.assertTrue(status["instanceId"])
                        return int(match.group(1)), status
                    time.sleep(0.1)
                self.fail("Launcher did not become ready")

            def stop():
                nonlocal process
                if process is not None:
                    process.terminate()
                    try:
                        process.wait(timeout=10)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait(timeout=5)
                    process = None

            try:
                port, first = start(0)
                occupied = subprocess.run(command + [str(port)], cwd=ROOT, capture_output=True, text=True, timeout=20)
                self.assertNotEqual(occupied.returncode, 0)
                self.assertIn("already in use", occupied.stderr)
                stop()
                _, second = start(port)
                self.assertNotEqual(first["instanceId"], second["instanceId"])
                self.assertEqual(first["snapshotId"], second["snapshotId"])
            finally:
                stop()


if __name__ == "__main__":
    unittest.main()
