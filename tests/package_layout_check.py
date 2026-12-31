"""DIR-03 slice: src/sael subpackages import cleanly, moved entry-point bodies live in the package, legacy launchers are wrappers."""
import importlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SUBPACKAGES = ["cli", "server", "core", "project", "source", "parsers", "traceability", "analysis",
               "combination", "verification", "review", "ai", "integration", "storage"]
MOVED = ("cli/main.py", "cli/serve_launch.py", "server/app.py", "integration/mcp.py")


def main():
    sys.path.insert(0, str(ROOT / "src"))
    pkg = importlib.import_module("sael")
    assert Path(pkg.__file__).parent == ROOT / "src" / "sael", pkg.__file__
    for name in SUBPACKAGES:
        importlib.import_module("sael." + name)
    for rel in MOVED:
        assert (ROOT / "src" / "sael" / rel).is_file(), rel
    for legacy in ("sael.py", "serve.py", "tools/launchers/sael_mcp.py"):
        text = (ROOT / legacy).read_text(encoding="utf8")
        assert len(text.splitlines()) < 30 and "src" in text, legacy
    print("package layout ok: %d subpackages" % len(SUBPACKAGES))


if __name__ == "__main__":
    main()
