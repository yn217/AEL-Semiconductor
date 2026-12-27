"""Check an installed offline bundle without opening a browser."""
import argparse
import json
import os
from pathlib import Path
import socket
import subprocess
from tempfile import TemporaryFile
import time
from urllib.error import URLError
from urllib.request import urlopen


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path)
    parser.add_argument("python", type=Path)
    parser.add_argument("--timeout", type=int, default=60)
    args = parser.parse_args()
    bundle = args.bundle.resolve()
    python = str(args.python.absolute())  # Keep the virtual environment's interpreter path.
    verify = [python, "-E", "-s", "-B", str(bundle / "release_bundle.py"), "verify", str(bundle)]
    subprocess.run(verify, check=True, cwd=bundle)
    probe = subprocess.run([python, "-E", "-s", "-B", "-c",
        "import sys; print(int(sys.prefix != sys.base_prefix))"],
        check=True, capture_output=True, text=True, cwd=bundle)
    if probe.stdout.strip() != "1":
        raise RuntimeError("An isolated virtual environment is required")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    # Resolving a venv's python symlink selects the base interpreter on Linux.
    command = [python, "-E", "-s", "-B", str(bundle / "sael.py"), "--project",
               str(bundle / "examples/sync_fifo"), "serve", "--no-open", "--port", str(port)]
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    log = TemporaryFile()
    process = subprocess.Popen(command, stdout=log, stderr=log,
                               creationflags=flags, cwd=bundle)
    try:
        deadline = time.monotonic() + args.timeout
        last = "no response"
        while time.monotonic() < deadline:
            if process.poll() is not None:
                raise RuntimeError("Bundle server exited before becoming ready")
            try:
                with urlopen(f"http://127.0.0.1:{port}/api/snapshot", timeout=5) as response:
                    if response.status == 200:
                        data = json.load(response)
                        if not data.get("records"):
                            raise RuntimeError("Snapshot contains no records")
                        break
                    last = f"HTTP {response.status}"
            except (URLError, TimeoutError) as exc:
                last = str(exc)
            time.sleep(.2)
        else:
            log.seek(0)
            detail = log.read()[-4096:].decode("utf8", errors="replace")
            raise TimeoutError(f"Bundle server did not become ready ({last}): {detail}")
        with urlopen(f"http://127.0.0.1:{port}/", timeout=5) as response:
            if response.status != 200 or b"<html" not in response.read().lower():
                raise RuntimeError("Workbench HTML unavailable")
        print("Offline bundle Workbench and snapshot OK")
    finally:
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
        log.close()
    subprocess.run(verify, check=True, cwd=bundle)


if __name__ == "__main__":
    main()
