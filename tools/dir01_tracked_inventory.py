"""Build and verify the DIR-01 inventory against an immutable Git tree."""
import argparse
import ast
import collections
import json
import pathlib
import posixpath
import re
import subprocess

ROOT = pathlib.Path(__file__).resolve().parents[1]
DEFAULT = ROOT / "inventory/dir01-tracked-ledger.json"


def git(*args, data=None):
    return subprocess.run(
        ["git", *args], cwd=ROOT, input=data, stdout=subprocess.PIPE,
        stderr=subprocess.PIPE, check=True,
    ).stdout


def tree(sha):
    result = {}
    for record in git("ls-tree", "-rz", "--full-tree", sha).split(b"\0"):
        if not record:
            continue
        meta, path = record.split(b"\t", 1)
        mode, kind, oid = meta.decode("ascii").split()
        result[path.decode("utf-8")] = (mode, kind, oid)
    return result


def blobs(oids):
    """Read each distinct object once without consulting the worktree."""
    ids = sorted(set(oids))
    if not ids:
        return {}
    raw = git("cat-file", "--batch", data=("\n".join(ids) + "\n").encode())
    result = {}
    offset = 0
    for oid in ids:
        end = raw.index(b"\n", offset)
        header = raw[offset:end].decode("ascii").split()
        if len(header) != 3 or header[:2] != [oid, "blob"]:
            raise ValueError("Unexpected Git object: " + str(header))
        size = int(header[2])
        result[oid] = raw[end + 1:end + 1 + size]
        offset = end + size + 2
    return result


def classify(path):
    parts = path.split("/")
    top = parts[0]
    categories = {
        "specifications": "specification", "docs": "documentation",
        "contracts": "contract", "src": "application-source",
        "tests": "test", "examples": "example", "evidence": "evidence",
        "viewer": "web-viewer", "tools": "development-tool",
        "inventory": "inventory", "management": "project-management",
        "audit": "audit", ".github": "ci-configuration", "ip_packs": "ip-catalog",
    }
    if top in categories:
        return categories[top]
    if len(parts) == 1 and path.endswith(".py"):
        return "root-python"
    if len(parts) == 1 and (path.startswith(".") or path in {
        "AGENTS.md", "README.md", "MANIFEST.in", "pyproject.toml",
        "requirements.txt", "LICENSE", "LICENSE.md", "provider-config.example.json",
    }):
        return "repository-configuration" if path != "README.md" else "documentation"
    return "unclassified"


def load_json_object(files, objects, path):
    return json.loads(objects[files[path][2]].decode("utf-8-sig")) if path in files else {}


def dependencies(path, content, files, modules):
    """Resolve static local Python and relative JS imports only."""
    found = set()
    if path.endswith(".py"):
        try:
            syntax = ast.parse(content.decode("utf-8-sig"))
        except (SyntaxError, UnicodeError, ValueError):
            return [], "parse-unavailable"
        module = path.removeprefix("src/").removesuffix(".py").replace("/", ".")
        package = module.removesuffix(".__init__") if path.endswith("/__init__.py") else module.rpartition(".")[0]
        for node in ast.walk(syntax):
            names = []
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                base = node.module or ""
                if node.level:
                    pieces = package.split(".") if package else []
                    if node.level > len(pieces):
                        continue
                    base = ".".join(pieces[:len(pieces) - node.level + 1] + ([base] if base else []))
                names = [base] + [base + "." + alias.name for alias in node.names]
            for name in names:
                if name in modules:
                    found.add(modules[name])
        return sorted(found - {path}), "static-python-imports"
    if path.endswith((".js", ".mjs")):
        try:
            source = content.decode("utf-8-sig")
        except UnicodeError:
            return [], "parse-unavailable"
        for spec in re.findall(r"""(?:\bfrom\s*|\bimport\s*\(?\s*)['"](\.[^'"]+)['"]""", source):
            target = posixpath.normpath(posixpath.join(posixpath.dirname(path), spec))
            for candidate in (target, target + ".js", target + ".mjs", target + "/index.js"):
                if candidate in files:
                    found.add(candidate)
                    break
        return sorted(found - {path}), "static-relative-js-imports"
    return [], "not-analyzed"


def build(sha):
    sha = git("rev-parse", "--verify", sha + "^{commit}").decode().strip()
    files = tree(sha)
    metadata = ["contracts/LEDGER.json", "inventory/dir-migration-ledger.json",
                "inventory/dir02-spec-moves.json", "inventory/dir03-package-moves.json",
                "inventory/dir06-test-moves.json", "inventory/dir06-followup-moves.json",
                "inventory/dir07-management.json"]
    needed = {v[2] for p, v in files.items()
              if v[1] == "blob" and (p.endswith((".py", ".js", ".mjs")) or p in metadata)}
    objects = blobs(needed)
    old = load_json_object(files, objects, metadata[1])
    statuses = {e["old_path"]: e.get("status", "unknown") for e in old.get("entries", [])}
    for e in old.get("entries", []):
        if e["new_path"] in files:
            statuses.setdefault(e["new_path"], e.get("status", "unknown"))
    statuses.update({e["path"]: e.get("status", "unknown")
                     for e in load_json_object(files, objects, metadata[0]).get("entries", [])})
    historical = collections.defaultdict(list)
    for e in load_json_object(files, objects, metadata[0]).get("entries", []):
        historical[e["path"]].append(e["legacy_path"])
    for e in old.get("entries", []):
        if e["old_path"] != e["new_path"]:
            historical[e["new_path"]].append(e["old_path"])
    for name in metadata[2:]:
        if name not in files:
            continue
        ledger = load_json_object(files, objects, name)
        for e in ledger.get("entries", ledger.get("moves", [])):
            if "old_path" in e and "new_path" in e:
                historical[e["new_path"]].append(e["old_path"])
    modules = {}
    for path in sorted(files):
        if path.endswith(".py"):
            name = path.removeprefix("src/").removesuffix(".py").replace("/", ".")
            if name.endswith(".__init__"):
                name = name.removesuffix(".__init__")
            modules.setdefault(name, path)
    entries = []
    duplicate = collections.defaultdict(list)
    for path, (mode, kind, oid) in sorted(files.items()):
        category = classify(path)
        deps, analysis = dependencies(path, objects.get(oid, b""), files, modules) if kind == "blob" else ([], "not-analyzed")
        status = statuses.get(path, "unknown")
        if status not in {"official", "candidate", "superseded", "unknown"}:
            status = "unknown"
        entries.append({
            "old_path": path, "new_path": path, "category": category,
            "status": status, "owner": "unassigned",
            "depends_on": deps, "dependency_analysis": analysis,
            "move_phase": 0, "action": "hold" if category == "unclassified" else "retain",
            "hold_reason": "Classification requires review" if category == "unclassified" else None,
            "historical_paths": sorted(set(historical.get(path, []))),
            "git_mode": mode, "git_type": kind, "git_oid": oid,
        })
        if kind == "blob":
            duplicate[oid].append(path)
    groups = [paths for _, paths in sorted(duplicate.items()) if len(paths) > 1]
    return {
        "schema": "dir01-tracked-ledger/v1", "base_sha": sha,
        "policy": "Current tracked paths retained; historical paths are references only. Ownership is unassigned because no owner assignments are recorded in the prior ledger. Approval is unknown unless recorded in prior ledgers. Static imports exclude dynamic dependencies.",
        "summary": {
            "files": len(entries),
            "categories": dict(sorted(collections.Counter(e["category"] for e in entries).items())),
            "statuses": dict(sorted(collections.Counter(e["status"] for e in entries).items())),
            "duplicate_groups": len(groups),
            "holds": sum(e["action"] == "hold" for e in entries),
        },
        "duplicate_groups": groups, "entries": entries,
    }


def validate(ledger):
    errors = []
    if __package__:
        from .dir_paths import safe_path
    else:
        from dir_paths import safe_path
    files = tree(ledger["base_sha"])
    entries = ledger["entries"]
    sources = [e["old_path"] for e in entries]
    if len(set(sources)) != len(sources) or set(sources) != set(files):
        errors.append("Source paths do not uniquely cover the baseline tree")
    targets = [e["new_path"].casefold() for e in entries]
    if len(set(targets)) != len(targets):
        errors.append("Destination collision (case-insensitive)")
    for e in entries:
        path = e["old_path"]
        target = e["new_path"]
        if not safe_path(path) or not safe_path(target):
            errors.append("Unsafe destination: " + target)
        if path in files and (e["git_mode"], e["git_type"], e["git_oid"]) != files[path]:
            errors.append("Git object mismatch: " + path)
        if e["category"] == "unclassified" and not e["hold_reason"]:
            errors.append("Unexplained classification hold: " + path)
        if e["action"] == "hold" and not e["hold_reason"]:
            errors.append("Unexplained hold: " + path)
        if e["action"] == "retain" and target != path:
            errors.append("Retained path changed: " + path)
        if e["status"] not in {"official", "candidate", "superseded", "unknown"}:
            errors.append("Unknown approval state: " + path)
        if any(dep not in files for dep in e["depends_on"]):
            errors.append("Unknown dependency: " + path)
        if len(set(e["depends_on"])) != len(e["depends_on"]) or path in e["depends_on"]:
            errors.append("Duplicate or self dependency: " + path)
        if ledger.get("schema") and not e.get("owner"):
            errors.append("Missing owner disposition: " + path)
    if ledger.get("schema"):
        summary = ledger.get("summary", {})
        expected = {
            "files": len(entries),
            "categories": dict(collections.Counter(e["category"] for e in entries)),
            "statuses": dict(collections.Counter(e["status"] for e in entries)),
            "duplicate_groups": len(ledger.get("duplicate_groups", [])),
            "holds": sum(e["action"] == "hold" for e in entries),
        }
        if summary != expected:
            errors.append("Inventory summary differs from entries")
        by_oid = collections.defaultdict(list)
        for e in entries:
            if e["git_type"] == "blob":
                by_oid[e["git_oid"]].append(e["old_path"])
        expected_groups = {frozenset(group) for group in by_oid.values() if len(group) > 1}
        actual_groups = [frozenset(group) for group in ledger.get("duplicate_groups", [])]
        if len(set(actual_groups)) != len(actual_groups) or set(actual_groups) != expected_groups:
            errors.append("Duplicate groups differ from Git objects")
    return errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    gen = sub.add_parser("generate")
    gen.add_argument("--baseline", required=True)
    gen.add_argument("--output", type=pathlib.Path, default=DEFAULT)
    check = sub.add_parser("check")
    check.add_argument("--ledger", type=pathlib.Path, default=DEFAULT)
    args = parser.parse_args()
    if args.command == "generate":
        ledger = build(args.baseline)
        errors = validate(ledger)
        if not errors:
            args.output.write_text(json.dumps(ledger, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    else:
        ledger = json.loads(args.ledger.read_text(encoding="utf-8-sig"))
        errors = validate(ledger)
    if errors:
        raise SystemExit("\n".join(errors[:30]))
    print(json.dumps(ledger["summary"], ensure_ascii=False))


if __name__ == "__main__":
    main()
