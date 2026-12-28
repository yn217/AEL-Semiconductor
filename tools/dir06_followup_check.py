"""Verify only the DIR-06 follow-up moves, without executing tests."""
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.test_inventory import SKIP_PY


def legacy_test_id(test_id):
    """Compare relocated imported TestCase IDs with their pre-move module IDs."""
    parts = test_id.split(".", 2)
    if len(parts) == 3 and parts[0] in {
        "unit", "integration", "acceptance", "security", "regression",
        "performance", "oracles", "contract", "e2e", "rtl",
    } and parts[1].startswith("test_"):
        return parts[1] + "." + parts[2]
    return test_id


def collect(path):
    # Load with the legacy module name so test IDs remain comparable.
    name = path.stem
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    previous = sys.modules.get(name)
    sys.modules[name] = module
    previous_path = sys.path[:]
    sys.path[:0] = [str(path.parent), str(ROOT / "tests")]  # Sibling and shared fixtures.
    try:
        spec.loader.exec_module(module)
        # Collection must not inherit a caller's `unittest -k` filter.
        suite = unittest.TestLoader().loadTestsFromModule(module)
        def walk(item):
            if isinstance(item, unittest.TestSuite):
                for child in item:
                    yield from walk(child)
            else:
                cls = type(item)
                yield dict(id=legacy_test_id(item.id()), skip=bool(getattr(item, "__unittest_skip__", False)
                    or getattr(cls, "__unittest_skip__", False)),
                    reason=getattr(item, "__unittest_skip_why__", getattr(cls, "__unittest_skip_why__", "")))
        return list(walk(suite))
    finally:
        sys.path[:] = previous_path
        if previous is None:
            sys.modules.pop(name, None)
        else:
            sys.modules[name] = previous


def check():
    ledger = json.loads((ROOT / "inventory/dir06-followup-moves.json").read_text(encoding="utf-8"))
    problems = []
    for entry in ledger["entries"]:
        old = ROOT / "tests" / entry["old_path"]
        new = ROOT / "tests" / entry["new_path"]
        if old.exists() or not new.is_file():
            problems.append("path: " + entry["old_path"])
            continue
        raw = new.read_bytes().replace(b"\r\n", b"\n")
        if hashlib.sha256(raw).hexdigest() != entry["sha256_after"]:
            problems.append("hash: " + entry["new_path"])
        if len(SKIP_PY.findall(raw.decode("utf-8"))) != entry["skip_markers"]:
            problems.append("skip markers: " + entry["new_path"])
        if collect(new) != entry["collection"]:
            problems.append("collection: " + entry["new_path"])
    return problems


if __name__ == "__main__":
    errors = check()
    print(json.dumps(dict(errors=errors, testsExecuted=False), ensure_ascii=False))
    sys.exit(bool(errors))
