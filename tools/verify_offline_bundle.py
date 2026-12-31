"""Verify an installed offline bundle against a disposable FIFO project."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import time
from urllib.error import URLError
from urllib.request import urlopen


def fingerprints(root):
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in root.rglob("*") if p.is_file()
            and ".sael-cache" not in p.relative_to(root).parts}


def verify(bundle, interpreter, workspace):
    if workspace.exists():
        raise ValueError("Workspace must be a new directory")
    env = os.environ.copy()
    env.pop("PYTHONPATH", None)
    launcher = bundle / "sael.py"
    command = [str(interpreter), "-I", "-B", str(launcher)]
    subprocess.run([str(interpreter), "-I", "-B", str(bundle / "src/sael/core/release_bundle.py"),
                    "verify", str(bundle)], env=env, check=True, capture_output=True)
    workspace.mkdir(parents=True)
    project = workspace / "fifo"
    shutil.copytree(bundle / "examples/sync_fifo", project,
                    ignore=shutil.ignore_patterns(".sael-cache", "__pycache__", "*.sqlite3"))
    original = fingerprints(project)
    results = []
    for phase in ("new", "existing"):
        check = subprocess.run([*command, "--project", str(project), "--format", "json", "check"],
                               env=env, cwd=workspace, capture_output=True, text=True, encoding="utf8")
        if check.returncode:
            raise RuntimeError("Project check failed: " + check.stderr[-1000:])
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        log = workspace / (phase + ".log")
        with log.open("wb") as stream:
            process = subprocess.Popen([*command, "--project", str(project), "serve", "--no-open",
                                        "--port", str(port)], cwd=workspace, env=env,
                                       stdout=stream, stderr=subprocess.STDOUT)
        try:
            deadline = time.monotonic() + 90
            while time.monotonic() < deadline:
                if process.poll() is not None:
                    raise RuntimeError("Server exited: " + log.read_text(errors="replace")[-1000:])
                try:
                    with urlopen(f"http://127.0.0.1:{port}/api/status", timeout=2) as response:
                        status = json.load(response)
                    if status.get("problem"):
                        raise RuntimeError(status["problem"])
                    if status.get("snapshotId") and not status.get("indexing"):
                        break
                except (URLError, TimeoutError, ConnectionError):
                    pass
                time.sleep(.2)
            else:
                raise RuntimeError("Server readiness timed out")
            with urlopen(f"http://127.0.0.1:{port}/", timeout=5) as response:
                if response.status != 200 or b"html" not in response.read().lower():
                    raise RuntimeError("Workbench HTML unavailable")
            results.append(dict(phase=phase, snapshot=status["snapshotId"], html="ok"))
        finally:
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=10)
    if original != fingerprints(project):
        raise RuntimeError("Project source changed")
    if results[0]["snapshot"] != results[1]["snapshot"]:
        raise RuntimeError("Snapshot changed on restart")
    return dict(manifest="ok", sourceUnchanged=True, launches=results)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path)
    parser.add_argument("interpreter", type=Path)
    parser.add_argument("workspace", type=Path)
    args = parser.parse_args()
    print(json.dumps(verify(args.bundle.resolve(), args.interpreter.resolve(), args.workspace.resolve())))
