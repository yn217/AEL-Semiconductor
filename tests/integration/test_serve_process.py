"""Exercise local launch, port exclusivity and restart in separate processes."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
from queue import Empty, Queue
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
import time
import unittest
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[2]


@contextmanager
def launch(project, port):
    command = [sys.executable, "-B", str(ROOT / "serve.py"), "--project", str(project), "--port", str(port)]
    process = subprocess.Popen(command, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                               text=True, encoding="utf-8", env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    lines = Queue()
    reader = Thread(target=lambda: [lines.put(line) for line in process.stdout], daemon=True)
    reader.start()
    try:
        try:
            line = lines.get(timeout=30)
        except Empty:
            raise AssertionError("Workbench did not announce its listener") from None
        if not line.startswith("http://127.0.0.1:"):
            raise AssertionError("Workbench exited before announcing its listener")
        yield process, line.split()[0], command
    finally:
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=10)
        reader.join(timeout=2)
        process.stdout.close()


class ServeProcessTest(unittest.TestCase):
    def test_exclusive_listener_and_restart(self):
        with TemporaryDirectory() as temp:
            project = Path(temp) / "fifo"
            shutil.copytree(ROOT / "examples/sync_fifo", project,
                            ignore=shutil.ignore_patterns(".sael-cache", ".sael-workbench"))
            with launch(project, 0) as (_, url, command):
                port = int(url.split(":")[-1].rstrip("/"))
                with urlopen(url + "api/status", timeout=10) as response:
                    first = json.load(response)["instanceId"]
                conflict = subprocess.run([*command[:-1], str(port)], cwd=ROOT, capture_output=True,
                                          timeout=20, env={**os.environ, "PYTHONIOENCODING": "utf-8"})
                self.assertNotEqual(conflict.returncode, 0)
            with launch(project, port) as (_, url, _):
                with urlopen(url + "api/status", timeout=10) as response:
                    self.assertNotEqual(first, json.load(response)["instanceId"])
