"""DIR-03 slice: src/sael skeleton imports cleanly and legacy flat entry points are untouched."""
import importlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SUBPACKAGES = ["cli", "server", "core", "project", "source", "parsers", "traceability", "analysis",
               "combination", "verification", "review", "ai", "integration", "storage"]


def main():
    sys.path.insert(0, str(ROOT / "src"))
    pkg = importlib.import_module("sael")
    assert Path(pkg.__file__).parent == ROOT / "src" / "sael", pkg.__file__
    for name in SUBPACKAGES:
        importlib.import_module("sael." + name)
    for legacy in ("sael.py", "serve.py", "sael_mcp.py"):
        assert (ROOT / legacy).is_file(), legacy
    print("package layout ok: %d subpackages" % len(SUBPACKAGES))


if __name__ == "__main__":
    main()
