"""C01: exercise the real local Workbench entry point and HTTP lifecycle."""
import argparse
import json
import platform
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from urllib.request import urlopen
from urllib.error import URLError

ROOT = Path(__file__).resolve().parents[1]


def status(port):
    with urlopen(f"http://127.0.0.1:{port}/api/status", timeout=3) as response:
        return json.load(response)


def ready(process, port):
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f"Server exited with {process.returncode}")
        try:
            result = status(port)
            if result["snapshotId"]:
                with urlopen(f"http://127.0.0.1:{port}/", timeout=5) as response:
                    assert response.status == 200 and b"<html" in response.read().lower()
                return result
            if result.get("problem"):
                raise RuntimeError(str(result["problem"]))
        except (URLError, TimeoutError, ConnectionError):
            pass
        time.sleep(.1)
    raise TimeoutError("Workbench did not become ready")


def stop(process):
    process.terminate()
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=10)


def run():
    with tempfile.TemporaryDirectory() as temp:
        project = Path(temp) / "fixture"
        shutil.copytree(ROOT / "examples/sync_fifo", project,
                        ignore=shutil.ignore_patterns(".sael-cache", "__pycache__"))
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        command = [sys.executable, "-B", str(ROOT / "sael.py"), "--project", str(project),
                   "serve", "--no-open", "--port", str(port)]
        with open(Path(temp) / "server.log", "w", encoding="utf8") as log:
            first = subprocess.Popen(command, cwd=ROOT, stdout=log, stderr=log)
            try:
                initial = ready(first, port)
                conflict = subprocess.run(command, cwd=ROOT, capture_output=True, timeout=30)
                assert conflict.returncode != 0, "Occupied port was accepted"
                assert status(port)["instanceId"] == initial["instanceId"]
            finally:
                stop(first)
            second = subprocess.Popen(command, cwd=ROOT, stdout=log, stderr=log)
            try:
                restarted = ready(second, port)
                assert restarted["snapshotId"] == initial["snapshotId"]
                assert restarted["instanceId"] != initial["instanceId"]
            finally:
                stop(second)
    return {"os": platform.platform(), "python": platform.python_version(),
            "snapshotId": initial["snapshotId"], "health": True, "workbenchHttp": True,
            "occupiedPortRejected": True, "restart": True}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    result = run()
    if args.report:
        args.report.write_text(json.dumps(result, indent=2) + "\n", encoding="utf8")
    print(json.dumps(result))
