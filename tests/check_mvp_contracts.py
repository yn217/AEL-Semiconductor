"""Validate schema syntax, OpenAPI document basics and SQLite DDL offline."""
import json
import argparse
import ast
import re
from pathlib import Path
import sqlite3
import sys
from jsonschema import Draft202012Validator

root = Path(__file__).resolve().parents[1]
schemas = list((root / "contracts/schemas").glob("*.json"))
for path in schemas:
    Draft202012Validator.check_schema(json.loads(path.read_text(encoding="utf8")))
api = json.loads((root / "contracts/api/openapi.json").read_text(encoding="utf8"))
assert api["openapi"].startswith("3.1.")
assert isinstance(api["paths"], dict) and api["paths"]


def validate_local_refs(document):
    """Check every OpenAPI local JSON pointer without fetching remote URLs."""
    def visit(value):
        if isinstance(value, dict):
            if "$ref" in value:
                ref = value["$ref"]
                if not isinstance(ref, str) or not (ref == "#" or ref.startswith("#/")):
                    raise ValueError(f"External or invalid OpenAPI reference: {ref}")
                target = document
                try:
                    for part in ref[2:].split("/") if ref != "#" else ():
                        if re.search(r"~(?![01])", part):
                            raise ValueError("Invalid JSON pointer escape")
                        part = part.replace("~1", "/").replace("~0", "~")
                        if isinstance(target, list):
                            if not re.fullmatch(r"0|[1-9][0-9]*", part):
                                raise ValueError("Invalid array index")
                            target = target[int(part)]
                        else:
                            target = target[part]
                except (KeyError, IndexError, TypeError, ValueError) as exc:
                    raise ValueError(f"Unresolved OpenAPI reference: {ref}") from exc
            for child in value.values():
                visit(child)
        elif isinstance(value, list):
            for child in value:
                visit(child)
    visit(document)


validate_local_refs(api)


def validate_post_allowlist(server_source, document):
    """Check literal POST allowlist entries against the OpenAPI contract."""
    tree = ast.parse(server_source)
    handlers = [node for node in ast.walk(tree)
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == "handle_post"]   # do_POST only adds the 500 catch-all around it
    if len(handlers) != 1:
        raise ValueError("Expected one POST handler")
    routes = set()
    for node in ast.walk(handlers[0]):
        if (isinstance(node, ast.Compare) and isinstance(node.left, ast.Attribute)
                and isinstance(node.left.value, ast.Name) and node.left.value.id == "self"
                and node.left.attr == "path" and len(node.ops) == 1
                and isinstance(node.ops[0], ast.NotIn)
                and isinstance(node.comparators[0], (ast.Tuple, ast.List))):
            routes.update(item.value for item in node.comparators[0].elts
                          if isinstance(item, ast.Constant) and isinstance(item.value, str)
                          and item.value.startswith("/api/v1/") and not item.value.endswith("/"))
    if not routes:
        raise ValueError("POST allowlist was not found")
    missing = sorted(route for route in routes if "post" not in document["paths"].get(route, {}))
    if missing:
        raise ValueError("POST routes missing from OpenAPI: " + ", ".join(missing))


validate_post_allowlist((root / "src/sael/server/app.py").read_text(encoding="utf8"), api)


def validate_get_routes(server_source, document):
    """Check literal GET /api/v1/ routes in respond() against the OpenAPI contract."""
    tree = ast.parse(server_source)
    handlers = [node for node in ast.walk(tree)
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == "respond"]
    if len(handlers) != 1:
        raise ValueError("Expected one GET respond handler")
    routes = set()
    for node in ast.walk(handlers[0]):
        if (isinstance(node, ast.Compare) and len(node.ops) == 1
                and isinstance(node.ops[0], ast.Eq)
                and isinstance(node.comparators[0], ast.Constant)
                and isinstance(node.comparators[0].value, str)
                and node.comparators[0].value.startswith("/api/v1/")):
            routes.add(node.comparators[0].value)
    if not routes:
        raise ValueError("GET /api/v1/ routes were not found")
    missing = sorted(route for route in routes if "get" not in document["paths"].get(route, {}))
    if missing:
        raise ValueError("GET routes missing from OpenAPI: " + ", ".join(missing))


validate_get_routes((root / "src/sael/server/app.py").read_text(encoding="utf8"), api)
operation_ids = set()
for route, methods in api["paths"].items():
    for method, operation in methods.items():
        if method not in {"get", "post", "put", "delete", "patch", "head", "options"}:
            continue
        operation_id = operation["operationId"]
        assert operation_id not in operation_ids, f"Duplicate operationId: {operation_id}"
        operation_ids.add(operation_id)
        parameters = [p for p in operation.get("parameters", []) if p.get("in") == "path"]
        assert {p["name"] for p in parameters} == set(re.findall(r"{([^}]+)}", route)), route
        assert all(p.get("required") is True for p in parameters), route
db = sqlite3.connect(":memory:")
try:
    db.executescript((root / "contracts/db/index-v1.sql").read_text(encoding="utf8"))
    assert db.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    assert db.execute("PRAGMA foreign_key_check").fetchall() == []
finally:
    db.close()
print(f"Schema syntax: {len(schemas)}; OpenAPI paths: {len(api['paths'])}; SQLite DDL: OK")


def check_mvp_sidecars(project):
    """Return bundle paths that fall outside the docs/19 single-record contract."""
    project = Path(project)
    paths = []
    sys.path.insert(0, str(root))
    from model_loader import read_object
    sidecar = project / ".sael"
    if not sidecar.is_dir():
        raise ValueError("Missing .sael directory")
    for path in sidecar.rglob("*"):
        if not path.is_file() or path.suffix.lower() not in {".json", ".yaml", ".yml"}:
            continue
        value = read_object(path, {})
        if isinstance(value, dict) and "records" in value and "kind" not in value:
            paths.append(path.relative_to(project).as_posix())
    return sorted(paths)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, default=root / "examples/sync_fifo")
    args = parser.parse_args()
    violations = check_mvp_sidecars(args.project)
    if violations:
        print("docs/19 requires one record per file:", *violations, sep="\n")
        raise SystemExit(1)
