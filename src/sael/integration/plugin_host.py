"""Isolated Plugin host (EXT-150-B): start, stop, timeout and response-size limit only.

Only runs a Python entry file from the bundled fixture root whose pinned sha256 matches
the manifest digest. No shell, no network grant, no caller-supplied commands.
Never writes to the application or its data; returns a result record only.
"""

from sael.project.resources import RESOURCE_ROOT
import contextlib
import hashlib
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

DEFAULT_TIMEOUT_S = 5.0
DEFAULT_MAX_RESPONSE_BYTES = 65536
STDERR_CAP = 4096
STOP_WAIT_S = 2.0
_FIXTURE_ROOT = (RESOURCE_ROOT / 'tests' / 'fixtures' / 'fake_plugin').resolve()
_PINNED_DIGESTS = {
    'fake_plugin.py': '6a3561614b6af2d025c4870c98996c0b19c09ac5feb57d2672dfee0cbc9ed25e',
    'fake_candidate_plugin.py': 'ba5ffdbd174af6c6ce5217c171aac99a3a2cce3ac7e175c30851d11f347dfa72',
    'fake_silent_plugin.py': '030f00a55b8a110acbc65c40029a1d46e5192f0aa14b6d8618d840e9d4a35069',
    'fake_stderr_plugin.py': '30da61e5afc4b8350cc02e18fcee41a349615d9c6bbd49322fdae798eab053e2',
}

if os.name == "nt":
    import ctypes
    from ctypes import wintypes

    class _BasicLimit(ctypes.Structure):
        _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                    ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                    ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                    ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD),
                    ("SchedulingClass", wintypes.DWORD)]

    class _IoCounters(ctypes.Structure):
        _fields_ = [(name, ctypes.c_uint64) for name in (
            "ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
            "ReadTransferCount", "WriteTransferCount", "OtherTransferCount")]

    class _ExtendedLimit(ctypes.Structure):
        _fields_ = [("BasicLimitInformation", _BasicLimit), ("IoInfo", _IoCounters),
                    ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                    ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]

    _k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _k32.CreateJobObjectW.restype = wintypes.HANDLE
    _k32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    _k32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    _k32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    _k32.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
    _k32.CloseHandle.argtypes = [wintypes.HANDLE]

    def _new_job():
        job = _k32.CreateJobObjectW(None, None)
        if not job:
            return None
        info = _ExtendedLimit()
        info.BasicLimitInformation.LimitFlags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not _k32.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info)):
            _k32.CloseHandle(job)
            return None
        return job
else:
    def _new_job():
        return None


def _stop(proc, job):
    if os.name == "nt":
        _k32.TerminateJobObject(job, 1)
        _k32.CloseHandle(job)
    else:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    with contextlib.suppress(OSError):
        proc.kill()


def _stop_and_wait(proc, job):
    _stop(proc, job)
    try:
        proc.wait(STOP_WAIT_S)
        return True
    except subprocess.TimeoutExpired:
        return False


_UNSTOPPED_DETAIL = "child process still running after stop; isolated and not waited for"


def _record(status, **extra):
    rec = {"status": status, "result": None, "detail": "", "exitCode": None, "stderr": ""}
    rec.update(extra)
    return rec


def _reject(detail):
    return _record("rejected", detail=detail)


def _normalized_digest(data):
    return hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest()


def _feed(stream, data):
    with contextlib.suppress(OSError), stream:
        stream.write(data)


def _reader(stream, cap, buf, over=None):
    while True:
        chunk = stream.read(4096)
        if not chunk:
            return
        room = cap - len(buf)
        if len(chunk) > room:
            buf.extend(chunk[:max(room, 0)])
            if over is not None:
                over.set()
                return
        else:
            buf.extend(chunk)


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


def _strict_response(text):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError('duplicate JSON member')
            result[key] = value
        return result

    def invalid_constant(value):
        raise ValueError('non-finite JSON number')

    return json.loads(text, object_pairs_hook=unique, parse_constant=invalid_constant)


def run_plugin(manifest, trusted_root, method, params=None, timeout_s=None, max_response_bytes=None):
    """Run one request. Only status 'ok' carries a result."""
    if not isinstance(manifest, dict):
        return _reject("manifest must be an object")
    for key in ("id", "version", "entry", "digest", "capabilities"):
        if key not in manifest:
            return _reject("manifest missing " + key)
    if (not all(isinstance(manifest[k], str) and manifest[k] for k in ('id', 'version', 'entry', 'digest'))
            or not isinstance(manifest['capabilities'], list)
            or not all(isinstance(c, str) and c for c in manifest['capabilities'])
            or not isinstance(method, str) or (params is not None and not isinstance(params, dict))):
        return _reject('invalid manifest or request fields')
    if method not in manifest["capabilities"]:
        return _reject("capability not declared: " + str(method))
    root = Path(trusted_root).resolve()
    if root != _FIXTURE_ROOT:
        return _reject("only the bundled fake plugin fixture is permitted")
    entry = (root / str(manifest["entry"])).resolve()
    pinned = _PINNED_DIGESTS.get(entry.name)
    if pinned is None or entry.parent != root or not entry.is_file():
        return _reject("entry is not a trusted fixture file")
    data = entry.read_bytes()
    if _normalized_digest(data) != pinned or manifest["digest"] != hashlib.sha256(data).hexdigest():
        return _reject("entry digest mismatch")

    timeout_s = DEFAULT_TIMEOUT_S if timeout_s is None else timeout_s
    cap = DEFAULT_MAX_RESPONSE_BYTES if max_response_bytes is None else max_response_bytes
    if (type(timeout_s) not in (int, float) or not 0 < timeout_s <= DEFAULT_TIMEOUT_S
            or type(cap) is not int or not 0 < cap <= DEFAULT_MAX_RESPONSE_BYTES):
        return _reject("invalid fixture execution limits")
    deadline = time.monotonic() + timeout_s
    request = {"jsonrpc": "2.0", "id": "req-1", "method": method, "params": params or {}}
    try:
        payload = (json.dumps(request, allow_nan=False) + "\n").encode()
    except (TypeError, ValueError, RecursionError):
        return _reject('request is not valid JSON')
    env = {k: os.environ[k] for k in ("SystemRoot", "PATH") if k in os.environ}
    out, err = bytearray(), bytearray()
    over_out = threading.Event()
    job = _new_job()
    if os.name == "nt" and job is None:
        return _reject("job object unavailable")
    work = tempfile.mkdtemp(prefix="plugin-host-")
    child_alive = False
    try:
        try:
            proc = subprocess.Popen([sys.executable, "-I", str(entry)], stdin=subprocess.PIPE,
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=work, env=env, shell=False,
                                    start_new_session=os.name != "nt")
        except OSError:
            if os.name == 'nt':
                _k32.CloseHandle(job)
            return _record('start_failed', detail='fixture process could not start')
        if os.name == "nt" and not _k32.AssignProcessToJobObject(job, proc._handle):
            child_alive = not _stop_and_wait(proc, job)
            if child_alive:
                return _record("unstopped", detail=_UNSTOPPED_DETAIL)
            return _reject("child process could not join job object")
        threads = [threading.Thread(target=_feed, args=(proc.stdin, payload), daemon=True),
                   threading.Thread(target=_reader, args=(proc.stdout, cap, out, over_out), daemon=True),
                   threading.Thread(target=_reader, args=(proc.stderr, STDERR_CAP, err), daemon=True)]
        for t in threads:
            t.start()
        status = None
        while proc.poll() is None:
            if over_out.is_set():
                status = "oversize"
                break
            if time.monotonic() >= deadline:
                status = "timeout"
                break
            time.sleep(0.01)
        child_alive = not _stop_and_wait(proc, job)
        stderr = bytes(err).decode("utf-8", "replace")
        if child_alive:
            return _record("unstopped", detail=_UNSTOPPED_DETAIL, stderr=stderr)
        for t in threads:
            t.join(2)
        proc.stdout.close()
        proc.stderr.close()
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
            resp = _strict_response(lines[0])
        except (ValueError, RecursionError):
            return _record("invalid_response", detail="not JSON", exitCode=code, stderr=stderr)
        if not isinstance(resp, dict) or resp.get("jsonrpc") != "2.0" or resp.get("id") != request["id"]:
            return _record("invalid_response", detail="not a matching JSON-RPC 2.0 response", exitCode=code, stderr=stderr)
        if 'result' in resp and 'error' in resp:
            return _record('invalid_response', detail='ambiguous JSON-RPC response', exitCode=code, stderr=stderr)
        if "error" in resp:
            return _record("plugin_error", detail=json.dumps(resp["error"]), exitCode=code, stderr=stderr)
        if "result" not in resp:
            return _record("invalid_response", detail="no result", exitCode=code, stderr=stderr)
        raw = _member_span(lines[0], "result").encode("utf-8")
        return _record("ok", result=resp["result"], raw=raw, exitCode=code, stderr=stderr)
    finally:
        if not child_alive:
            shutil.rmtree(work, ignore_errors=True)


def fixture_manifest(entry_path, capabilities=("fake.echo",)):
    entry = Path(entry_path)
    return {"manifestVersion": 1, "id": "ael.fixture.fake", "version": "1.0.0", "entry": entry.name,
            "digest": hashlib.sha256(entry.read_bytes()).hexdigest(), "capabilities": list(capabilities)}
