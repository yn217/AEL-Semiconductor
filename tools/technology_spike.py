"""Reproduce the local DEV-001 startup and source-position checks.

Reports omit project paths, source text and environment secrets. Run on each OS.
"""
import argparse
from contextlib import contextmanager
from hashlib import sha256
from importlib import metadata
import json
from pathlib import Path
import platform
import queue
import re
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]

# Focused DEV-001 probes. Product acceptance suites run separately.
POSITION_PROBES = (
    'unit.test_sv_adapter.SvAdapterTest.test_fifo_ast_anchor_relocates_after_comments',
    'unit.test_sv_adapter.SvAdapterTest.test_list_declarators_have_independent_relocatable_anchors',
    'unit.test_sv_adapter.SvAdapterTest.test_literal_backticks_do_not_disable_source_anchors',
    'unit.test_sv_unit_stream.UnitStreamTest.test_multiline_design_unit_headers',
    'unit.test_sv_unit_stream.UnitStreamTest.test_standalone_directives_preserve_source_positions',
    'unit.test_source_range.SourceRangeTest.test_unicode_crlf_and_limits',
)


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def code_digest():
    """Identify the executable inputs independent of checkout line endings."""
    paths = list(ROOT.glob('*.py'))
    for directory in ('viewer', 'contracts'):
        paths.extend(p for p in (ROOT / directory).rglob('*') if p.is_file()
                     and p.suffix in {'.py', '.js', '.mjs', '.css', '.html', '.json', '.sql'})
    paths.extend(ROOT / 'tests' / 'unit' / name for name in ('unit.test_sv_adapter.py', 'unit.test_sv_unit_stream.py',
                                                   'unit.test_source_range.py'))
    paths.extend((Path(__file__).resolve(), ROOT / 'requirements.txt'))
    result = sha256()
    for path in sorted(set(paths), key=lambda p: p.relative_to(ROOT).as_posix()):
        raw = path.read_bytes().replace(b'\r\n', b'\n')
        result.update(path.relative_to(ROOT).as_posix().encode() + b'\0' + sha256(raw).digest())
    return result.hexdigest()


def dependency(name):
    try:
        dist = metadata.distribution(name)
        licenses = [v for v in dist.metadata.get_all('Classifier', []) if v.startswith('License ::')]
        return dict(version=dist.version, licenses=licenses,
                    licenseExpression=dist.metadata.get('License-Expression'))
    except metadata.PackageNotFoundError:
        return dict(version=None, licenses=[], licenseExpression=None)


def environment():
    return dict(os=platform.system(), release=platform.release(), python=platform.python_version(),
                sqlite=sqlite3.sqlite_version,
                dependencies={name: dependency(name) for name in ('pyslang', 'jsonschema', 'PyYAML', 'pypdf')})


@contextmanager
def server(project, port=0):
    code = 'from serve import run; import sys; run(sys.argv[1], int(sys.argv[2]))'
    process = subprocess.Popen([sys.executable, '-B', '-c', code, str(project), str(port)],
                               cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                               text=True, encoding='utf-8', errors='replace')
    lines = queue.Queue()
    def read_output():
        for line in process.stdout:
            lines.put(line)
        lines.put(None)
    thread = threading.Thread(target=read_output, daemon=True)
    thread.start()
    try:
        line = lines.get(timeout=90)
        match = re.match(r'http://127\.0\.0\.1:\d+/', line or '')
        if not match:
            raise RuntimeError('Server exited before announcing its URL')
        yield match.group(0)
    finally:
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=10)
        thread.join(timeout=2)
        process.stdout.close()


def snapshot(url):
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        with urlopen(url + 'api/snapshot', timeout=90) as response:
            data = json.load(response)
            if response.status == 200:
                return response.status, data['snapshotId']
            if response.status != 202:
                raise RuntimeError('Unexpected snapshot response')
        time.sleep(.1)
    raise RuntimeError('Snapshot indexing timed out')


def run_spike():
    checks = []
    def check(name, passed, **details):
        checks.append(dict(name=name, passed=bool(passed), **details))
    fixture = ROOT / 'examples/sync_fifo'
    inputs = {p.relative_to(fixture).as_posix(): digest(p) for p in fixture.rglob('*')
              if p.is_file() and not any(part in ('.sael-cache', '.sael-workbench', '__pycache__')
                                         for part in p.relative_to(fixture).parts)}
    with tempfile.TemporaryDirectory(prefix='sael-spike-') as tmp:
        project = Path(tmp) / 'fifo'
        shutil.copytree(fixture, project, ignore=shutil.ignore_patterns('.sael-cache', '.sael-workbench', '__pycache__'))
        with server(project) as url:
            status, first = snapshot(url)
            check('loopback snapshot', status == 200 and len(first) == 64, status=status)
            port = int(url.split(':')[-1].strip('/'))
            with urlopen(url, timeout=30) as response:
                check('health: root served', response.status == 200 and response.read(1) != b'',
                      status=response.status)
            with socket.create_connection(('127.0.0.1', port), timeout=5):
                pass
            # The occupied listener must prevent a second instance from binding.
            code = 'from serve import run; import sys; run(sys.argv[1], int(sys.argv[2]))'
            conflict = subprocess.run([sys.executable, '-B', '-c', code, str(project), str(port)],
                                      cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=30)
            check('occupied port rejected', conflict.returncode != 0 and
                  b'OSError' in conflict.stderr, exitCode=conflict.returncode)
        with server(project, port) as url:
            status, second = snapshot(url)
            check('restart preserves snapshot', status == 200 and first == second, status=status)
            check('restart reuses released port', url.endswith(f':{port}/'))
        try:
            socket.create_connection(('127.0.0.1', port), timeout=2).close()
            stopped = False
        except OSError:
            stopped = True
        check('stopped server releases port', stopped)
    command = [sys.executable, '-B', '-m', 'unittest', *POSITION_PROBES]
    # unittest resolves these names from tests without requiring it to be a package.
    result = subprocess.run(command, cwd=ROOT / 'tests', capture_output=True, timeout=180)
    skipped = b'skipped=' in result.stderr or b'no tests ran' in result.stderr.lower()
    output = (result.stdout + result.stderr).decode('utf8', errors='replace').replace(str(ROOT), '<project>')
    check('focused source position probes', result.returncode == 0 and not skipped, exitCode=result.returncode,
          workingDirectory='tests', command=['python', '-B', '-m', 'unittest', *POSITION_PROBES],
          output=output[:16000], outputSha256=sha256(result.stdout + result.stderr).hexdigest(), skipped=skipped)
    return dict(environment=environment(), codeSha256=code_digest(),
                fixtureSha256=sha256(json.dumps(inputs, sort_keys=True).encode()).hexdigest(),
                checks=checks, passed=all(c['passed'] for c in checks))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--report', type=Path, help='Write a local JSON report')
    args = parser.parse_args()
    try:
        report = run_spike()
    except (OSError, RuntimeError, subprocess.TimeoutExpired, queue.Empty, ValueError, KeyError) as exc:
        print('DEV-001 failed:', type(exc).__name__, file=sys.stderr)
        return 1
    payload = json.dumps(report, ensure_ascii=False, indent=2)
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(payload + '\n', encoding='utf8')
    print(payload)
    return 0 if report['passed'] else 1


if __name__ == '__main__':
    sys.exit(main())
