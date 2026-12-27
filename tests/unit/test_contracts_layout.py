import ast
import copy
import json
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import check_md_links  # noqa: E402
import contracts_ledger  # noqa: E402

LEDGER = contracts_ledger.load()
ENTRIES = LEDGER["entries"]
OLD_LITERAL = re.compile(r"^(schemas|db)/[\w.-]+\.(json|sql)$|^api/(openapi|combination-openapi|semantic-trace-openapi)[\w.-]*\.json$")
HISTORICAL = {"tests/readiness/test_cross_contract_static.py", "tools/validate_cross_contract_static.py",
              "tests/unit/test_contracts_layout.py", "tests/regression/test_dir_inventory.py"}


def string_literals(path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    docs = {id(n.body[0].value) for n in ast.walk(tree)
            if isinstance(n, (ast.Module, ast.FunctionDef, ast.ClassDef, ast.AsyncFunctionDef))
            and n.body and isinstance(n.body[0], ast.Expr) and isinstance(n.body[0].value, ast.Constant)}
    return [n.value for n in ast.walk(tree)
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs]


def tracked_python():
    out = subprocess.check_output(["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard", "*.py"],
                                  cwd=ROOT).decode().split("\0")
    return [f for f in out if f and (ROOT / f).is_file()]


class LedgerConsistency(unittest.TestCase):
    def test_ledger_matches_disk(self):
        self.assertEqual(contracts_ledger.check(), [])

    def test_legacy_directories_are_gone(self):
        for area in contracts_ledger.AREAS:
            self.assertFalse((ROOT / area).exists(), area)

    def test_official_and_candidate_are_distinguished(self):
        official = {e["path"] for e in ENTRIES if e["status"] == "official"}
        candidate = {e["path"] for e in ENTRIES if e["status"] == "candidate"}
        self.assertTrue({"contracts/schemas/project.schema.json", "contracts/schemas/record.schema.json",
                         "contracts/api/openapi.json", "contracts/db/index-v1.sql"} <= official)
        self.assertIn("contracts/api/combination-openapi-candidate.json", candidate)
        self.assertFalse(official & candidate)
        self.assertEqual(len(official) + len(candidate), len(ENTRIES))

    def test_content_unchanged_since_move(self):
        for e in ENTRIES:
            self.assertEqual(contracts_ledger.sha256_file(ROOT / e["path"]), e["sha256"], e["path"])

    def test_dir_inventory_ledger_agrees(self):
        dir_ledger = json.loads((ROOT / "inventory" / "dir-migration-ledger.json").read_text(encoding="utf-8"))
        moves = contracts_ledger.legacy_to_new(LEDGER)
        rows = [e for e in dir_ledger["entries"] if e["category"] == "contract"]
        self.assertTrue(rows)
        for e in rows:
            self.assertEqual(e["new_path"], moves[e["old_path"]])
            self.assertEqual(e["status"], next(x["status"] for x in ENTRIES if x["legacy_path"] == e["old_path"]))


class LedgerFailures(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        shutil.copytree(ROOT / "contracts", self.root / "contracts")
        self.ledger = self.root / "contracts" / "LEDGER.json"

    def tearDown(self):
        self.tmp.cleanup()

    def errors(self):
        return contracts_ledger.check(str(self.ledger), str(self.root))

    def test_clean_copy_passes(self):
        self.assertEqual(self.errors(), [])

    def test_changed_content_detected(self):
        target = self.root / "contracts" / "api" / "openapi.json"
        target.write_bytes(target.read_bytes() + b" ")
        self.assertEqual(self.errors(), ["content changed since move: contracts/api/openapi.json"])

    def test_unlisted_file_detected(self):
        (self.root / "contracts" / "db" / "extra.sql").write_text("select 1;", encoding="utf-8")
        self.assertTrue(any("ledger/disk mismatch" in e for e in self.errors()))

    def test_missing_file_detected(self):
        (self.root / "contracts" / "db" / "index-v1.sql").unlink()
        self.assertTrue(any("ledger/disk mismatch" in e for e in self.errors()))

    def test_wrong_status_detected(self):
        data = copy.deepcopy(LEDGER)
        next(e for e in data["entries"] if e["path"] == "contracts/schemas/project.schema.json")["status"] = "candidate"
        self.ledger.write_text(json.dumps(data), encoding="utf-8")
        self.assertEqual(self.errors(), ["status inconsistent with name: contracts/schemas/project.schema.json"])

    def test_legacy_file_left_behind_detected(self):
        (self.root / "schemas").mkdir()
        (self.root / "schemas" / "project.schema.json").write_text("{}", encoding="utf-8")
        self.assertEqual(self.errors(), ["legacy file still present: schemas/project.schema.json"])


class ContractValidity(unittest.TestCase):
    def test_every_schema_is_a_valid_json_schema(self):
        from jsonschema import Draft202012Validator
        for e in ENTRIES:
            if e["area"] == "schemas":
                Draft202012Validator.check_schema(json.loads((ROOT / e["path"]).read_text(encoding="utf-8")))

    def test_openapi_documents_load(self):
        for e in ENTRIES:
            if e["area"] == "api":
                doc = json.loads((ROOT / e["path"]).read_text(encoding="utf-8"))
                self.assertTrue(doc["openapi"].startswith("3."), e["path"])
                self.assertTrue(doc["paths"], e["path"])

    def test_official_openapi_refs_resolve(self):
        doc = json.loads((ROOT / "contracts" / "api" / "openapi.json").read_text(encoding="utf-8"))

        def refs(node):
            if isinstance(node, dict):
                for k, v in node.items():
                    if k == "$ref":
                        yield v
                    else:
                        yield from refs(v)
            elif isinstance(node, list):
                for v in node:
                    yield from refs(v)
        count = 0
        for ref in refs(doc):
            if ref.startswith("#/"):
                target = doc
                for part in ref[2:].split("/"):
                    target = target[part.replace("~1", "/").replace("~0", "~")]
                count += 1
        self.assertGreater(count, 0)

    def test_index_ddl_executes(self):
        db = sqlite3.connect(":memory:")
        db.executescript((ROOT / "contracts" / "db" / "index-v1.sql").read_text(encoding="utf-8"))
        self.assertTrue(db.execute("select count(*) from sqlite_master where type='table'").fetchone()[0] > 0)

    def test_existing_api_paths_are_unchanged_in_content(self):
        entry = next(e for e in ENTRIES if e["legacy_path"] == "api/openapi.json")
        self.assertEqual(contracts_ledger.sha256_file(ROOT / entry["path"]), entry["sha256"])
        doc = json.loads((ROOT / entry["path"]).read_text(encoding="utf-8"))
        self.assertTrue("/api/v1/source-overview" in doc["paths"])


class NoDanglingReferences(unittest.TestCase):
    def test_code_uses_no_old_contract_paths(self):
        found = []
        for f in tracked_python():
            if f in HISTORICAL or f.startswith(("docs/", "examples/")):
                continue
            try:
                literals = string_literals(ROOT / f)
            except (SyntaxError, UnicodeDecodeError):
                continue
            found += [f + ": " + s for s in literals if OLD_LITERAL.match(s)]
        self.assertEqual(found, [])

    def test_referenced_contract_files_exist(self):
        pat = re.compile(r"contracts/(?:schemas|api|db)/[\w.-]+\.(?:json|sql)")
        missing = []
        for f in tracked_python():
            if f.startswith(("docs/", "examples/")):
                continue
            try:
                text = (ROOT / f).read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue
            missing += [f + ": " + m for m in pat.findall(text) if not (ROOT / m).is_file()]
        self.assertEqual(missing, [])

    def test_markdown_links_to_old_contract_paths_resolve_through_ledger(self):
        legacy = []
        errors = check_md_links.check(["README.md", "AGENTS.md", "docs"], legacy)
        self.assertEqual([e for e in errors if "schemas/" in e or "api/" in e or "db/" in e], [])
        self.assertTrue(legacy)
        self.assertEqual(check_md_links.check_file(ROOT / "README.md"), [])

    def test_unknown_old_contract_link_is_still_broken(self):
        with tempfile.TemporaryDirectory() as d:
            md = Path(d) / "a.md"
            md.write_text("[x](../schemas/no-such.schema.json)\n", encoding="utf-8")
            self.assertEqual(len(check_md_links.check_file(md)), 1)

    def test_legacy_map_points_at_existing_files(self):
        for old, new in contracts_ledger.legacy_to_new(LEDGER).items():
            self.assertFalse((ROOT / old).exists(), old)
            self.assertTrue((ROOT / new).is_file(), new)


if __name__ == "__main__":
    unittest.main()
