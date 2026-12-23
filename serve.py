"""Compatibility launcher: the implementation lives in src/sael/server/app.py (DIR-03)."""
import importlib
import sys
from pathlib import Path

_SRC = str(Path(__file__).resolve().parent / "src")
if sys.path[:1] != [_SRC]:  # src must precede the root so `sael` is the package, not sael.py
    sys.path.insert(0, _SRC)

_app = importlib.import_module("sael.server.app")
_launch = importlib.import_module("sael.cli.serve_launch")
_app.main = _launch.main  # legacy `serve.main`
if __name__ == "__main__":
    sys.exit(_launch.main())
sys.modules[__name__] = _app
