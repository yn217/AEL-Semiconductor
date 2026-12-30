"""D15 acceptance through the CLI. Oracle uses Python itertools, independently
of the production counting, ranking and paging implementation.
"""
import tests  # checkout bootstrap
from itertools import combinations_with_replacement, product
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import model_loader
from combination_catalog import CombinationCatalog
from unit.test_combination_catalog import fixture as catalog_fixture


class EnumerationCliOracleTests(unittest.TestCase):
    def test_ten_operations_paged_and_scoped(self):
        _, fixture_entries, _, _ = catalog_fixture()
        with TemporaryDirectory() as folder:
            project = Path(folder) / "fifo"
            shutil.copytree(ROOT / "examples/sync_fifo", project,
                            ignore=shutil.ignore_patterns(".sael-cache", ".sael-workbench"))
            model = model_loader.load(project)
            anchors = [r["id"] for r in model.by_kind["Anchor"] if r["id"] in model.resolved]
            replacements = {"snap-fixture": model.snapshot_id, "COMP-FIFO": "CMP-FIFO",
                            "ANC-REQ-007": anchors[0], "ANC-REQ-004": anchors[1]}

            def replace(value):
                if isinstance(value, str):
                    return replacements.get(value, value)
                if isinstance(value, list):
                    return [replace(v) for v in value]
                if isinstance(value, dict):
                    return {k: replace(v) for k, v in value.items()}
                return value

            entries = replace(fixture_entries)
            operation = next(e for e in entries if e["kind"] == "OperationDefinition")
            operation_count = sum(e["kind"] == "OperationDefinition" for e in entries)
            entries.extend(dict(operation, id=f"OP-EXTRA-{i}") for i in range(10 - operation_count))
            ops = sorted(e["id"] for e in entries if e["kind"] == "OperationDefinition")
            self.assertEqual(len(ops), 10)
            self.assertEqual(CombinationCatalog(model, entries).errors, {})
            catalog = project / "analysis/catalog-oracle.json"
            catalog.parent.mkdir(exist_ok=True)
            catalog.write_text(json.dumps(dict(catalog=entries, cases=[])), encoding="utf8")

            def call(kind, cursor=None, expect_error=False):
                cmd = [sys.executable, "-B", str(ROOT / "sael.py"), "--project", str(project),
                       "--format", "json", "combination-explore", "--input", "analysis/catalog-oracle.json",
                       "--kind", kind, "--all-operations", "--size", "200"]
                if cursor is not None:
                    cmd.extend(["--cursor", json.dumps(cursor)])
                response = subprocess.run(cmd, capture_output=True, text=True, encoding="utf8")
                if expect_error:
                    self.assertNotEqual(response.returncode, 0)
                    return
                self.assertEqual(response.returncode, 0, response.stderr)
                return json.loads(response.stdout)["data"]

            oracles = {
                "simultaneous_pair": list(combinations_with_replacement(ops, 2)),
                "ordered_pair": list(product(ops, repeat=2)),
                "simultaneous_triple": list(combinations_with_replacement(ops, 3)),
            }
            self.assertEqual([len(x) for x in oracles.values()], [55, 100, 220])
            pair_cursor = None
            for kind, expected in oracles.items():
                with self.subTest(kind=kind):
                    result = call(kind)
                    if kind == "simultaneous_pair":
                        pair_cursor = result["cursor"]
                    rows = list(result["rows"])
                    while not result["cursor"]["exhausted"]:
                        result = call(kind, result["cursor"])
                        rows.extend(result["rows"])
                    self.assertEqual(int(result["total"]), len(expected))
                    self.assertEqual([int(r["ordinal"]) for r in rows], list(range(len(expected))))
                    actual = [tuple(r["value"]) for r in rows]
                    self.assertEqual(actual, expected)
                    self.assertEqual(len(set(actual)), len(expected))
                    self.assertFalse(result["evaluated"] or result["approved"])
                    scope = result["scope"]
                    self.assertEqual(scope["maxArity"], 3)
                    self.assertEqual({r["kind"]: r["count"] for r in scope["notEnumerated"]},
                                     {"ordered_triple": sum(1 for _ in product(ops, repeat=3)),
                                      "simultaneous_quad": sum(1 for _ in combinations_with_replacement(ops, 4)),
                                      "arity_five_or_more": None})
            ordered = set(oracles["ordered_pair"])
            self.assertIn((ops[0], ops[1]), ordered)
            self.assertIn((ops[1], ops[0]), ordered)
            call("ordered_pair", pair_cursor, expect_error=True)
            # Resource/phase/time are outside skeleton enumeration and remain unexpanded.
            self.assertIn("before phase/resource/time", result["scope"]["note"])


if __name__ == "__main__":
    unittest.main()
