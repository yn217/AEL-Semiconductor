"""Isolated Plugin host (EXT-150-B): start, stop, timeout and response-size limit only.

Only runs a Python entry file inside an explicitly trusted fixture root whose sha256
matches the manifest digest. No shell, no network grant, no caller-supplied commands.
Never writes to the application or its data; returns a result record only.
"""

from sael.project.resources import RESOURCE_ROOT
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

DEFAULT_TIMEOUT_S = 5.0
DEFAULT_MAX_RESPONSE_BYTES = 65536
STDERR_CAP = 4096
_FIXTURE_ROOT = (RESOURCE_ROOT / 'tests' / 'fixtures' / 'fake_plugin').resolve()
_FIXTURE_ENTRIES = frozenset(('fake_plugin.py', 'fake_candidate_plugin.py'))


def _record(status, **extra):
    rec = {"status": status, "result": None, "detail": "", "exitCode": None, "stderr": ""}
    rec.update(extra)
    return rec


def _reject(detail):
    return _record("rejected", detail=detail)


def _reader(stream, cap, buf, flag):
    while True:
        chunk = stream.read(4096)
        if not chunk:
            return
        room = cap - len(buf)
        buf.extend(chunk[:max(room, 0)])
        if len(chunk) > room:
            flag.set()
            return


_WS = " \t\r\n"


def _skip(text, i):
    while i < len(text) and text[i] in _WS:
        i += 1
    return i


def _member_span(text, name):
    """Source text of top-level member `name` in a valid JSON object (last occurrence, as json.loads keeps)."""
    dec = json.JSONDecoder()
    span = None
    i = _skip(text, 0) + 1
    while True:
        i = _skip(text, i)
        key, i = dec.raw_decode(text, i)
        i = _skip(text, i) + 1
        i = _skip(text, i)
        start = i
        _, i = dec.raw_decode(text, i)
        if key == name:
            span = text[start:i]
        i = _skip(text, i)
        if text[i] == "}":
            return span
        i += 1


def run_plugin(manifest, trusted_root, method, params=None, timeout_s=None, max_response_bytes=None):
    """Run one request. Only status 'ok' carries a result."""
    if not isinstance(manifest, dict):
        return _reject("manifest must be an object")
    for key in ("id", "version", "entry", "digest", "capabilities"):
        if key not in manifest:
            return _reject("manifest missing " + key)
    if method not in manifest["capabilities"]:
        return _reject("capability not declared: " + str(method))
    root = Path(trusted_root).resolve()
    if root != _FIXTURE_ROOT:
        return _reject("only the bundled fake plugin fixture is permitted")
    entry = (root / str(manifest["entry"])).resolve()
    if entry.parent != root or entry.name not in _FIXTURE_ENTRIES or not entry.is_file():
        return _reject("entry is not a trusted fixture file")
    if hashlib.sha256(entry.read_bytes()).hexdigest() != manifest["digest"]:
        return _reject("entry digest mismatch")

    timeout_s = DEFAULT_TIMEOUT_S if timeout_s is None else timeout_s
    cap = DEFAULT_MAX_RESPONSE_BYTES if max_response_bytes is None else max_response_bytes
    if (type(timeout_s) not in (int, float) or not 0 < timeout_s <= DEFAULT_TIMEOUT_S
            or type(cap) is not int or not 0 < cap <= DEFAULT_MAX_RESPONSE_BYTES):
        return _reject("invalid fixture execution limits")
    request = {"jsonrpc": "2.0", "id": "req-1", "method": method, "params": params or {}}
    env = {k: os.environ[k] for k in ("SystemRoot", "PATH") if k in os.environ}
    out, err = bytearray(), bytearray()
    over_out, over_err = threading.Event(), threading.Event()
    with tempfile.TemporaryDirectory(prefix="plugin-host-") as work:
        proc = subprocess.Popen([sys.executable, "-I", str(entry)], stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=work, env=env, shell=False)
        threads = [threading.Thread(target=_reader, args=(proc.stdout, cap, out, over_out), daemon=True),
                   threading.Thread(target=_reader, args=(proc.stderr, STDERR_CAP, err, over_err), daemon=True)]
        for t in threads:
            t.start()
        try:
            proc.stdin.write((json.dumps(request) + "\n").encode())
            proc.stdin.close()
        except OSError:
            pass
        deadline = time.monotonic() + timeout_s
        status = None
        while proc.poll() is None:
            if over_out.is_set():
                status = "oversize"
                break
            if time.monotonic() >= deadline:
                status = "timeout"
                break
            time.sleep(0.01)
        if status:
            proc.kill()
        proc.wait()
        for t in threads:
            t.join(2)
        stderr = bytes(err).decode("utf-8", "replace")
        code = proc.returncode
        if over_out.is_set() and status is None:
            status = "oversize"
        if status == "oversize":
            return _record("oversize", detail="response exceeded %d bytes" % cap, exitCode=code, stderr=stderr)
        if status == "timeout":
            return _record("timeout", detail="no completion within %ss" % timeout_s, exitCode=code, stderr=stderr)
        if code != 0:
            return _record("crashed", detail="nonzero exit", exitCode=code, stderr=stderr)
        try:
            text = bytes(out).decode("utf-8")
        except UnicodeDecodeError:
            return _record("invalid_response", detail="not UTF-8", exitCode=code, stderr=stderr)
        lines = text.split("\n")
        if len(lines) != 2 or lines[1] != "" or not lines[0]:
            return _record("invalid_response", detail="expected exactly one newline-terminated response",
                           exitCode=code, stderr=stderr)
        try:
            resp = json.loads(lines[0])
        except (ValueError, RecursionError):
            return _record("invalid_response", detail="not JSON", exitCode=code, stderr=stderr)
        if not isinstance(resp, dict) or resp.get("jsonrpc") != "2.0" or resp.get("id") != request["id"]:
            return _record("invalid_response", detail="not a matching JSON-RPC 2.0 response", exitCode=code, stderr=stderr)
        if "error" in resp:
            return _record("plugin_error", detail=json.dumps(resp["error"]), exitCode=code, stderr=stderr)
        if "result" not in resp:
            return _record("invalid_response", detail="no result", exitCode=code, stderr=stderr)
        raw = _member_span(lines[0], "result").encode("utf-8")
        return _record("ok", result=resp["result"], raw=raw, exitCode=code, stderr=stderr)


def fixture_manifest(entry_path, capabilities=("fake.echo",)):
    entry = Path(entry_path)
    return {"manifestVersion": 1, "id": "ael.fixture.fake", "version": "1.0.0", "entry": entry.name,
            "digest": hashlib.sha256(entry.read_bytes()).hexdigest(), "capabilities": list(capabilities)}
