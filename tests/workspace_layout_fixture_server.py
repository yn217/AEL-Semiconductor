"""Serve an isolated copy of the FIFO project for workspace browser tests."""
from contextlib import contextmanager
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
from threading import Thread

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import serve


@contextmanager
def workspace_fixture_server():
    with TemporaryDirectory() as temp:
        project = shutil.copytree(ROOT / "examples/sync_fifo", Path(temp) / "fixture",
                                  ignore=shutil.ignore_patterns(".sael-cache"))
        with serve.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler) as server:
            server.project = project
            server.state = serve.State(server)
            server.state.refresh()
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                yield f"http://127.0.0.1:{server.server_port}/"
            finally:
                server.shutdown()
                thread.join()


if __name__ == "__main__":
    with workspace_fixture_server() as url:
        print("WORKSPACE_FIXTURE " + url, flush=True)
        sys.stdin.readline()
