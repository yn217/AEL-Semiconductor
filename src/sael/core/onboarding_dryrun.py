"""EXT-110 dry-run: list unregistered artifacts and planned sidecars. Never writes to the project."""
import argparse
import hashlib
import json
import os
import stat
import sys
from pathlib import Path

KINDS = {".md": "spec", ".markdown": "spec", ".sv": "rtl", ".v": "rtl", ".svh": "rtl", ".vh": "rtl"}
SKIP_DIRS = {".git", ".sael-cache", ".sael"}
SIDECAR_LIMIT = 1 << 20


def _linked(path):
    """Reject Windows junctions and other reparse points as well as symlinks."""
    try:
        info = path.lstat()
        return stat.S_ISLNK(info.st_mode) or bool(getattr(info, 'st_file_attributes', 0)
                                                 & getattr(stat, 'FILE_ATTRIBUTE_REPARSE_POINT', 0x400))
    except OSError:
        return True


def sha256(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def walk(root):
    """Yield (relative, path, state) for every file; symlinks are never followed."""
    for base, dirs, names in os.walk(root, followlinks=False):
        base = Path(base)
        kept = []
        for d in sorted(dirs):
            if d in SKIP_DIRS:
                continue
            if _linked(base / d):
                yield (base / d).relative_to(root).as_posix(), base / d, "denied"
            else:
                kept.append(d)
        dirs[:] = kept
        for n in sorted(names):
            p = base / n
            yield p.relative_to(root).as_posix(), p, "denied" if _linked(p) or not p.is_file() else "ok"


def snapshot(root):
    return {rel: sha256(p) for rel, p, st in walk(root) if st == "ok"}


def registered(root):
    paths, problems = {}, []
    folder = root / ".sael" / "artifacts"
    if ((root / ".sael").exists() and _linked(root / ".sael")) or (folder.exists() and _linked(folder)):
        return paths, ["Linked sidecar directory denied"]
    if folder.is_dir():
        for f in sorted(folder.glob("*.json")):
            try:
                if _linked(f) or not f.is_file():
                    raise ValueError("not a regular sidecar")
                if f.stat().st_size > SIDECAR_LIMIT:
                    raise ValueError("too large")
                obj = json.loads(f.read_text(encoding="utf8"))
                rel = obj["path"]
                if not isinstance(rel, str) or not rel:
                    raise ValueError("invalid artifact path")
                if rel in paths:
                    paths[rel] = None
                    problems.append(f"Duplicate artifact path: {rel}")
                else:
                    paths[rel] = obj
            except (ValueError, KeyError, TypeError, OSError) as e:
                problems.append(f"Unreadable sidecar {f.name}: {type(e).__name__}")
    return paths, problems


def dry_run(root):
    root = Path(root).resolve()
    if not root.is_dir():
        raise ValueError("Expected a project directory")
    before = snapshot(root)
    sidecars_before = snapshot(root / ".sael") if (root / ".sael").is_dir() and not _linked(root / ".sael") else {}
    regs, problems = registered(root)
    entries, planned = [], []
    for rel, path, st in walk(root):
        kind = KINDS.get(path.suffix.lower())
        if st == "denied":
            entries.append(dict(path=rel, disposition="denied", reason="link or non-regular file"))
        elif kind is None:
            entries.append(dict(path=rel, disposition="unsupported", reason="format not supported"))
        elif rel not in before:
            entries.append(dict(path=rel, kind=kind, disposition="blocked", reason="file appeared after initial snapshot"))
        elif rel in regs:
            state = ("conflicting_registration" if regs[rel] is None else
                     "unchanged" if regs[rel].get("contentHash") == before.get(rel) else "digest_differs")
            entries.append(dict(path=rel, kind=kind, disposition="registered", state=state, rawDigest=before.get(rel)))
        else:
            aid = f"ART-{kind.upper()}-" + hashlib.sha256(rel.encode()).hexdigest()[:20].upper()
            sidecar = f".sael/artifacts/{aid}.json"
            if "Linked sidecar directory denied" in problems:
                entries.append(dict(path=rel, kind=kind, disposition="blocked", rawDigest=before[rel],
                                    reason="linked sidecar directory denied"))
                continue
            if os.path.lexists(root / sidecar):
                entries.append(dict(path=rel, kind=kind, disposition="blocked", rawDigest=before[rel],
                                    reason="planned sidecar already exists"))
                continue
            entries.append(dict(path=rel, kind=kind, disposition="unregistered", rawDigest=before[rel],
                                plannedSidecar=sidecar))
            planned.append(sidecar)
    after = snapshot(root)
    sidecars_after = snapshot(root / ".sael") if (root / ".sael").is_dir() and not _linked(root / ".sael") else {}
    return dict(root=str(root), dryRun=True, entries=entries, plannedSidecars=planned, problems=problems,
                sourceHashesUnchanged=before == after and sidecars_before == sidecars_after,
                filesHashed=len(before), reviewState="candidate", verification="not_run",
                limits=["inventory only; no parse, profile or requirement recovery",
                        "total of unknown assets is not asserted"])


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("root", type=Path)
    args = ap.parse_args(argv)
    try:
        print(json.dumps(dry_run(args.root), ensure_ascii=False, indent=2))
    except ValueError as e:
        print(str(e), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
