"""Check relative Markdown links (file part only) in given files/directories."""
import json
import re
import sys
from pathlib import Path

LINK = re.compile(r"(?<!\!)\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
SKIP = ("http://", "https://", "mailto:", "#")


ROOT = Path(__file__).resolve().parents[1]


def legacy_contract_paths():
    """Old schemas/api/db paths mapped to their contracts/ location (contracts/LEDGER.json)."""
    ledger = ROOT / "contracts" / "LEDGER.json"
    if not ledger.is_file():
        return {}
    entries = json.loads(ledger.read_text(encoding="utf-8"))["entries"]
    return {e["legacy_path"]: e["path"] for e in entries}


def check_file(md: Path, legacy=None):
    """Return broken links; links to a moved contract's old path are appended to `legacy` (not errors)."""
    errors = []
    moved = legacy_contract_paths()
    text = md.read_text(encoding="utf-8", errors="replace")
    in_fence = False
    for no, line in enumerate(text.splitlines(), 1):
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        for target in LINK.findall(line):
            if target.startswith(SKIP):
                continue
            path = target.split("#", 1)[0]
            if path and not (md.parent / path).exists():
                new = _moved_target(md, path, moved)
                if new:
                    if legacy is not None:
                        legacy.append(f"{md}:{no}: legacy link {target} -> {new}")
                else:
                    errors.append(f"{md}:{no}: broken link {target}")
    return errors


def _moved_target(md, path, moved):
    try:
        rel = (md.parent / path).resolve().relative_to(ROOT).as_posix()
    except ValueError:
        return None
    new = moved.get(rel)
    return new if new and (ROOT / new).is_file() else None


def check(paths, legacy=None):
    errors = []
    for p in map(Path, paths):
        files = sorted(p.rglob("*.md")) if p.is_dir() else [p]
        for f in files:
            errors.extend(check_file(f, legacy))
    return errors


if __name__ == "__main__":
    old_links = []
    errs = check(sys.argv[1:] or ["README.md", "AGENTS.md", "docs"], old_links)
    print("\n".join(errs) or "ok")
    print(f"legacy contract links resolved via contracts/LEDGER.json: {len(old_links)}")
    sys.exit(1 if errs else 0)
