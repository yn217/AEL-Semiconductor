"""Compare readiness declaration locations with their pinned Git baseline.

Read-only suggestions. A matching declaration line does not approve its scope.
"""
import argparse
import difflib
import hashlib
import json
from pathlib import Path
import re
import subprocess

if __package__:
    from .validate_readiness_trace import MATRIX, SOURCES, definitions, read_json
else:
    from validate_readiness_trace import MATRIX, SOURCES, definitions, read_json


def git_blob(raw):
    raw = raw.replace(b"\r\n", b"\n")
    return hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()


def classify(old, current):
    if current is None:
        return "missing_declaration"
    if old is None:
        return "baseline_unavailable"
    if old["text"] != current["text"]:
        return "declaration_changed"
    return "moved" if old["source"] != current["source"] else "unchanged"


def declaration(root, source):
    if not source or "line" not in source:
        return None
    lines = (root / source["path"]).read_text(encoding="utf8").splitlines()
    line = source["line"]
    return dict(source=source, text=lines[line - 1]) if 1 <= line <= len(lines) else None


def section_context(lines):
    """Map lines to their nearest Markdown heading, ignoring fenced examples."""
    heading, fence, contexts = None, None, []
    for line in lines:
        marker = re.match(r"^\s{0,3}(`{3,}|~{3,})", line)
        if marker:
            token = marker[1]
            if fence is None:
                fence = token
            elif token[0] == fence[0] and len(token) >= len(fence):
                fence = None
        elif fence is None:
            match = re.match(r"^#{1,6}\s+(.+?)\s*#*\s*$", line)
            if match:
                heading = match[1]
        contexts.append(heading)
    return contexts


def changed_regions(old, new):
    """Describe changed text even when declaration lines themselves did not move."""
    before = old.decode("utf8").splitlines()
    after = new.decode("utf8").splitlines()
    old_sections, new_sections = section_context(before), section_context(after)
    def region(start, end, sections):
        return dict(startLine=start + 1, lineCount=end - start,
                    sections=list(dict.fromkeys(s for s in sections[start:end] if s)))
    return [dict(baseline=region(i, j, old_sections), current=region(k, l, new_sections))
            for op, i, j, k, l in difflib.SequenceMatcher(None, before, after).get_opcodes()
            if op != "equal"]


def file_change(path, old, new, include_diffs):
    result = dict(path=path, baselineBlob=git_blob(old), currentBlob=git_blob(new))
    result["regions"] = changed_regions(old, new)
    if include_diffs:
        old_lines = old.replace(b"\r\n", b"\n").decode("utf8").splitlines(keepends=True)
        new_lines = new.replace(b"\r\n", b"\n").decode("utf8").splitlines(keepends=True)
        result["diff"] = "".join(difflib.unified_diff(old_lines, new_lines,
            fromfile="baseline/" + path, tofile="current/" + path))
    return result


def unmapped_declarations(current, matrix):
    """Find current declarations absent from the pinned trace, including new IDs."""
    rows = []
    for group in ("requirements", "acceptance", "devTasks"):
        mapped = {row["id"] for row in matrix[group]}
        for uid in sorted(set(current[group]) - mapped):
            rows.append(dict(group=group, id=uid, source=current[group][uid]["source"]))
    return rows


def compare(root, include_diffs=False):
    root = Path(root).resolve()
    matrix = read_json(root / MATRIX)
    commit = matrix["baselineCommit"]
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError("Invalid baseline commit")
    current = definitions(root)
    allowed = set(SOURCES.values())
    pinned = allowed | {"AGENTS.md", "docs/specification-cross-review-round1.md",
                        "docs/unified-implementation-task-contract.md", "docs/implementation-readiness-gate.md"}
    if set(matrix["sourceBlobs"]) != pinned:
        raise ValueError("Unexpected pinned source set")
    baseline = {}
    diagnostics, changed_files = [], []
    for path in sorted(pinned):
        proc = subprocess.run(["git", "show", f"{commit}:{path}"], cwd=root, capture_output=True)
        if proc.returncode or git_blob(proc.stdout) != matrix["sourceBlobs"].get(path):
            diagnostics.append(dict(path=path, reason="baseline_blob_unavailable_or_mismatch"))
            continue
        baseline[path] = proc.stdout.decode("utf8").splitlines()
        try:
            raw = (root / path).read_bytes()
        except FileNotFoundError:
            diagnostics.append(dict(path=path, reason="current_file_missing"))
            continue
        if git_blob(raw) != matrix["sourceBlobs"][path]:
            changed_files.append(file_change(path, proc.stdout, raw, include_diffs))
    rows = []
    for group in ("requirements", "acceptance", "devTasks"):
        for row in matrix[group]:
            uid, source = row["id"], row["source"]
            if source.get("path") not in allowed or "line" not in source:
                continue
            lines = baseline.get(source["path"])
            line = source["line"]
            old = (dict(source=source, text=lines[line - 1])
                   if lines and 1 <= line <= len(lines) and uid in lines[line - 1] else None)
            new_source = current[group].get(uid, {}).get("source")
            new = declaration(root, new_source)
            state = classify(old, new)
            if state != "unchanged":
                rows.append(dict(id=uid, state=state, baseline=old, current=new))
    return dict(baselineCommit=commit, diagnostics=diagnostics, changedFiles=changed_files, changes=rows,
                unmappedDeclarations=unmapped_declarations(current, matrix),
                note="Suggestions only. Review scope, evidence and dependencies before updating pins.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--diff", action="store_true", help="include unified diffs for changed pinned files")
    args = parser.parse_args()
    print(json.dumps(compare(args.root, args.diff), ensure_ascii=True, indent=2))


if __name__ == "__main__":
    main()
