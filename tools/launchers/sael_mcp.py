"""Compatibility launcher: the implementation lives in src/sael/integration/mcp.py (DIR-03)."""
import importlib
import sys
from pathlib import Path

_SRC = str(Path(__file__).resolve().parents[2] / "src")
if sys.path[:1] != [_SRC]:  # src must precede the root so `sael` is the package, not sael.py
    sys.path.insert(0, _SRC)

_mcp = importlib.import_module("sael.integration.mcp")
if __name__ == "__main__":
    _mcp.main()
sys.modules[__name__] = _mcp
