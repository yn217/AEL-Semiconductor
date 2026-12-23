"""Check relative Markdown links (file part only) in given files/directories."""
import re
import sys
from pathlib import Path

LINK = re.compile(r"(?<!\!)\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
SKIP = ("http://", "https://", "mailto:", "#")


def check_file(md: Path):
    errors = []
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
                errors.append(f"{md}:{no}: broken link {target}")
    return errors


def check(paths):
    errors = []
    for p in map(Path, paths):
        files = sorted(p.rglob("*.md")) if p.is_dir() else [p]
        for f in files:
            errors.extend(check_file(f))
    return errors


if __name__ == "__main__":
    errs = check(sys.argv[1:] or ["README.md", "AGENTS.md", "docs"])
    print("\n".join(errs) or "ok")
    sys.exit(1 if errs else 0)
