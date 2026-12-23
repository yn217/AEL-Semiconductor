"""Compatibility launcher: the implementation lives in src/sael/cli/main.py (DIR-03)."""
import importlib
import sys
from pathlib import Path

_SRC = str(Path(__file__).resolve().parent / "src")
if sys.path[:1] != [_SRC]:  # src must precede the root so `sael` is the package, not sael.py
    sys.path.insert(0, _SRC)

if __name__ == "__main__":
    _main = importlib.import_module("sael.cli.main")
    sys.stdout.reconfigure(encoding="utf8")
    sys.stderr.reconfigure(encoding="utf8")
    sys.exit(_main.main())
else:
    # `import sael` from the repository root must yield the package, not this file.
    sys.modules.pop(__name__, None)
    importlib.import_module("sael")
