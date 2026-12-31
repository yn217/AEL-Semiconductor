"""Run the existing check CLI twice on an isolated, network-blocked copy."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from sael.cli.main import CHECK_ENGINE
from sael.source.model_loader import diagnostic_sort_key

GUARD = """
import os, socket
def deny(*args, **kwargs):
    with open(os.environ["SAEL_CHECK_NETWORK_LOG"], "a", encoding="utf-8") as log:
        log.write("network attempt\\n")
    raise OSError("network disabled for check reproducibility")
socket.socket.connect = deny
socket.socket.connect_ex = deny
socket.socket.sendto = deny
socket.create_connection = deny
socket.getaddrinfo = deny
socket.gethostbyname = deny
socket.gethostbyname_ex = deny
"""
IGNORED = shutil.ignore_patterns(".sael-cache", ".git", "__pycache__", "*.pyc")


def _inventory(root):
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(root.rglob("*")) if p.is_file() and p.suffix != ".pyc" and
            not any(part in (".sael-cache", ".git", "__pycache__") for part in p.relative_to(root).parts)}


def check_reproducibility(project, launcher, strict=False, timeout=90):
    """Return a reproducibility report. CLI exit semantics remain unchanged."""
    with tempfile.TemporaryDirectory(prefix="sael-check-preview-") as temp:
        root = Path(temp)
        guard = root / "guard"
        guard.mkdir()
        (guard / "sitecustomize.py").write_text(GUARD, encoding="utf-8")
        network_log = root / "network.log"
        before = _inventory(Path(project))
        digest = hashlib.sha256(json.dumps(before, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        runs = []
        copies_unchanged = True
        for seed in ("1", "2"):
            run_root = root / ("run-" + seed)
            run_root.mkdir()
            copy = run_root / "project"
            shutil.copytree(project, copy, ignore=IGNORED)
            if _inventory(copy) != before:
                return dict(status="input_changed", inputDigest=digest, runs=runs, approvable=False)
            env = dict(os.environ, PYTHONPATH=str(guard), PYTHONHASHSEED=seed,
                       PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1", OPENAI_API_KEY="",
                       ANTHROPIC_API_KEY="", SAEL_CHECK_NETWORK_LOG=str(network_log),
                       LOCALAPPDATA=str(run_root / "local"), XDG_CACHE_HOME=str(run_root / "cache"))
            cmd = [sys.executable, str(Path(launcher).resolve()), "--project", str(copy),
                   "--format", "json", "check"] + (["--strict"] if strict else [])
            try:
                done = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                                      timeout=timeout, env=env, cwd=run_root)
            except subprocess.TimeoutExpired:
                return dict(status="timeout", inputDigest=digest, runs=runs, approvable=False)
            try:
                data = json.loads(done.stdout)
                diagnostics = data["diagnostics"]
                ordered = diagnostics == sorted(diagnostics, key=diagnostic_sort_key)
                version = data.get("checkEngine")
                valid = isinstance(diagnostics, list) and version == CHECK_ENGINE and ordered
            except (ValueError, KeyError, TypeError):
                valid, version, diagnostics = False, None, []
            runs.append(dict(seed=seed, exitCode=done.returncode, engine=version, valid=valid,
                             diagnostics=diagnostics,
                             stdoutDigest=hashlib.sha256(done.stdout.encode()).hexdigest(),
                             stderrDigest=hashlib.sha256(done.stderr.encode()).hexdigest()))
            copies_unchanged &= _inventory(copy) == before
        network = network_log.exists() and bool(network_log.read_text(encoding="utf-8").strip())
        unchanged = copies_unchanged and before == _inventory(Path(project))
        stable = all(r["valid"] for r in runs) and all(
            runs[0][k] == runs[1][k] for k in ("exitCode", "stdoutDigest", "stderrDigest", "diagnostics", "engine"))
        return dict(status="reproduced" if stable and not network and unchanged else "not_reproduced",
                    inputDigest=digest, runs=runs, runIsolation="independent_project_and_cache",
                    networkAttempted=network, inputsUnchanged=unchanged,
                    approvable=False)
