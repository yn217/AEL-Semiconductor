"""Exercise the real local server entry point using an isolated FIFO project."""
import json
import platform
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from urllib.error import URLError
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]


def status(port):
    with urlopen(f'http://127.0.0.1:{port}/api/status', timeout=1) as response:
        return json.load(response)


def wait_ready(process, port):
    deadline = time.monotonic() + 60
    state = None
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f'Server exited with {process.returncode}')
        try:
            state = status(port)
            if state.get('problem'):
                raise RuntimeError(state['problem'])
            if state.get('snapshotId') and not state.get('indexing'):
                return state
        except (URLError, TimeoutError, ConnectionError):
            pass
        time.sleep(.15)
    raise RuntimeError(f'Server readiness timed out: {state}')


def stop(process):
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=10)


def main():
    with tempfile.TemporaryDirectory() as folder:
        project = Path(folder) / 'fifo'
        shutil.copytree(ROOT / 'examples/sync_fifo', project,
                        ignore=shutil.ignore_patterns('.sael-cache', '__pycache__'))
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            port = sock.getsockname()[1]
        command = [sys.executable, str(ROOT / 'serve.py'), '--project', str(project), '--port', str(port)]
        log = Path(folder) / 'server.log'
        def launch():
            with log.open('ab') as stream:
                return subprocess.Popen(command, cwd=ROOT, stdout=stream, stderr=subprocess.STDOUT)
        first = launch()
        try:
            initial = wait_ready(first, port)
            conflict = launch()
            try:
                if conflict.wait(timeout=60) == 0:
                    raise RuntimeError('Occupied port was accepted')
            finally:
                stop(conflict)
        except BaseException:
            print(log.read_text(encoding='utf8', errors='replace')[-3000:], file=sys.stderr)
            raise
        finally:
            stop(first)
        restarted = launch()
        try:
            final = wait_ready(restarted, port)
            if initial['snapshotId'] != final['snapshotId']:
                raise RuntimeError('Snapshot changed on restart')
            if initial['instanceId'] == final['instanceId']:
                raise RuntimeError('Server instance did not change')
        finally:
            stop(restarted)
        print(json.dumps(dict(os=platform.system(), python=platform.python_version(),
                              health='ok', occupiedPort='rejected', restart='ok',
                              snapshotId=initial['snapshotId'], sameSnapshot=True,
                              browser='not_run'), ensure_ascii=False))


if __name__ == '__main__':
    main()
