"""Run repository tests against the source checkout and its compatibility aliases."""
from pathlib import Path
import sys

root = Path(__file__).resolve().parents[1]
for directory in (root / "compat" / "python", root / "src"):
    path = str(directory)
    if path not in sys.path:
        sys.path.insert(0, path)
