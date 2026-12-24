"""Serve an isolated DEMO status fixture for manual in-app browser inspection."""
import argparse
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import serve
from ui_status_fixture import status_model


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=8765)
    args = parser.parse_args()
    with TemporaryDirectory() as folder:
        project = shutil.copytree(serve.PROJECT, Path(folder) / 'demo',
                                  ignore=shutil.ignore_patterns('.sael-cache'))
        model = status_model(project, folder)
        with serve.ThreadingHTTPServer(('127.0.0.1', args.port), serve.Handler) as server:
            server.project = project
            server.state = serve.State(server)
            server.state.publish(model)
            print(f'DEMO status fixture http://127.0.0.1:{server.server_port}/', flush=True)
            server.serve_forever()


if __name__ == '__main__':
    main()
