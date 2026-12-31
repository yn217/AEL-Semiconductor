"""CLI-AT-01/02, AT-011/013/017/025. Uses only a temporary FIFO project."""
import io
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import model_loader
import sael


class TestModelCLI(unittest.TestCase):
    def test_missing_or_malformed_pattern_expectations(self):
        for expected in (None, '', {}, [], [None], [{'expected': 'ok', 'timing': 'edge'}]):
            with self.subTest(expected=expected):
                self.assertTrue(model_loader.missing_pattern_expectation(
                    {'kind': 'VerificationPattern', 'expected': expected}))
        self.assertFalse(model_loader.missing_pattern_expectation({'kind': 'Requirement'}))

    def test_independent_parent_cycles_report_members_only(self):
        self.assertEqual([], self.cli(0, "check", "--rule", "HIER-001")["diagnostics"])
        parents = {"REQ-FIFO-001": "REQ-FIFO-001",
                   "REQ-FIFO-002": "REQ-FIFO-003-A",
                   "REQ-FIFO-003-A": "REQ-FIFO-003-B",
                   "REQ-FIFO-003-B": "REQ-FIFO-002",
                   "REQ-FIFO-003-C": "REQ-FIFO-003-B"}
        for child, parent in parents.items():
            path = self.side / "requirements" / f"{child}.json"
            record = json.loads(path.read_text("utf8"))
            record["parent"] = parent
            path.write_text(json.dumps(record), encoding="utf8")
        diagnostics = self.cli(1, "check", "--strict", "--rule", "HIER-001")["diagnostics"]
        self.assertEqual({d["entityId"] for d in diagnostics if d["blocking"]},
                         {"REQ-FIFO-001", "REQ-FIFO-002", "REQ-FIFO-003-A", "REQ-FIFO-003-B"})

    def test_duplicate_id_reports_all_source_paths_and_excludes_record(self):
        original = self.side / 'requirements/REQ-FIFO-006.json'
        for name in ('duplicate-a.json', 'duplicate-b.json'):
            shutil.copy(original, self.side / name)
        model = model_loader.load(self.root)
        errors = [d for d in model.diagnostics if d['ruleId'] == 'ID-001'
                  and d['entityId'] == 'REQ-FIFO-006']
        self.assertEqual(len(errors), 1)
        self.assertEqual(len(errors[0]['sourcePaths']), 3)
        self.assertNotIn('REQ-FIFO-006', model.records)

    def test_bundle_missing_expectations_reports_pattern_ids(self):
        paths = [self.side / 'patterns' / f'{pid}.json'
                 for pid in ('VP-FIFO-003-01', 'VP-FIFO-003-02')]
        records = [json.loads(path.read_text('utf8')) for path in paths]
        del records[0]['expected']
        del records[1]['expected'][0]['observables']
        for path in paths:
            path.unlink()
        (self.side / 'patterns/BUNDLE-TEST.json').write_text(
            json.dumps(dict(schemaVersion=1, records=records)), encoding='utf8')
        model = model_loader.load(self.root, allow_bundles=True)
        self.assertTrue(model.fatal)
        self.assertEqual({d['entityId'] for d in model.diagnostics if d['ruleId'] == 'VP-001'},
                         {'VP-FIFO-003-01', 'VP-FIFO-003-02'})
        self.assertTrue(any(d['ruleId'] == 'SCH-001' for d in model.diagnostics))

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = shutil.copytree(ROOT / "examples/sync_fifo", Path(temp.name) / "fifo")
        self.side = self.root / ".sael"

    def cli(self, code, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            actual = sael.main(["--project", str(self.root), "--format", "json", *args])
        self.assertEqual(code, actual, err.getvalue() or out.getvalue()[:500])
        if code == 0:
            self.assertEqual("", err.getvalue())
        return json.loads(out.getvalue())

    def test_queries(self):
        result = self.cli(0, "check")
        self.assertEqual(result, self.cli(0, "check"))

        self.assertFalse(result["summary"]["blocking"])
        self.assertTrue(self.cli(1, "check", "--strict")["summary"]["blocking"])
        self.assertEqual(sael.location(r"C:\path\a.sv:9:8"), (r"C:\path\a.sv", 9, 8))
        hit = self.cli(0, "trace", str(self.root / "rtl/sync_fifo.sv") + ":26:3")["data"]
        self.assertIn("REQ-FIFO-003-A", hit["entityIds"])
        self.assertEqual(self.cli(0, "trace", "rtl/sync_fifo.sv:26:46")["data"]["status"], "empty")
        self.assertTrue(self.cli(0, "contract", "rtl/sync_fifo.sv", "--line", "26")["data"]["patterns"])
        inspected = self.cli(0, "inspect", "VP-FIFO-003-01", "--field", "CP-01")["data"]
        self.assertEqual(inspected["links"][0]["spans"][0]["span"]["startLine"], 17)
        component = self.cli(0, "inspect", "CMP-FIFO")["data"]["typedComponent"]
        self.assertEqual(component["portWidths"]["wr_data"], 32)
        self.assertEqual(component["rtlCheck"]["status"], "matched")
        self.cli(2, "inspect", "VP-FIFO-003-01", "--field", "BAD")

    def test_strict_check_is_deterministic_across_processes(self):
        command = [sys.executable, '-B', str(ROOT / 'sael.py'), '--project', str(self.root),
                   '--format', 'json', 'check', '--strict']
        results = []
        for seed in ('1', '42'):
            proc = subprocess.run(command, cwd=ROOT, env={**os.environ, 'PYTHONHASHSEED': seed},
                                  capture_output=True, timeout=60)
            self.assertEqual(proc.returncode, 1, proc.stderr.decode(errors='replace'))
            self.assertTrue(json.loads(proc.stdout)['diagnostics'])
            results.append((proc.stdout, proc.stderr))
        self.assertEqual(results[0], results[1])
    def test_faults(self):
        (self.side / "traces/TR-RTL-003-A.json").unlink()
        req = self.side / "requirements/REQ-FIFO-003.json"
        obj = model_loader.read_object(req)
        obj["parent"] = "REQ-FIFO-003-B"
        req.write_text(json.dumps(obj), "utf8")
        link = self.side / "traces/TR-RTL-003-C.json"
        obj = model_loader.read_object(link)
        obj["relation"] = "refines"
        link.write_text(json.dumps(obj), "utf8")
        shutil.copy(req.parent / "REQ-FIFO-006.json", self.side / "duplicate.json")
        errors = self.cli(1, "check")["diagnostics"]
        self.assertTrue({"ID-001", "TRC-001", "HIER-001", "TRC-002", "REF-001"} <=
                        {x["ruleId"] for x in errors if x["blocking"]})
        pattern = self.side / "patterns/VP-FIFO-003-01.json"
        obj = model_loader.read_object(pattern)
        obj["expected"] = []
        pattern.write_text(json.dumps(obj), "utf8")
        self.assertIn("VP-001", {x["ruleId"] for x in self.cli(2, "check")["diagnostics"]})

    def test_missing_pattern_expectation_or_observable(self):
        pattern_id = "VP-FIFO-003-01"
        path = self.side / "patterns" / f"{pattern_id}.json"
        original = path.read_bytes()
        normal = self.cli(0, "check", "--rule", "VP-001")
        self.assertEqual([], normal["diagnostics"])
        for field in ("pattern.expected", "checkpoint.expected", "checkpoint.observables"):
            with self.subTest(field=field):
                record = json.loads(original)
                if field == "pattern.expected":
                    del record["expected"]
                else:
                    del record["expected"][0][field.split(".")[1]]
                path.write_text(json.dumps(record), "utf8")
                diagnostics = self.cli(2, "check", "--strict", "--rule", "VP-001")["diagnostics"]
                self.assertTrue(any(d["ruleId"] == "VP-001" and d["entityId"] == pattern_id
                                    and d["blocking"] for d in diagnostics), diagnostics)
                self.assertTrue(any(d["ruleId"] == "SCH-001" and d["blocking"]
                                    for d in diagnostics), diagnostics)
        path.write_bytes(original)
        self.assertEqual(normal, self.cli(0, "check", "--rule", "VP-001"))

    def test_strict_loader_rejects_isolated_identity_relation_and_hierarchy_faults(self):
        cases = (
            ("ID-001", "REQ-FIFO-006", "requirements/REQ-FIFO-006.json", None, None),
            ("TRC-002", "TR-RTL-003-C", "traces/TR-RTL-003-C.json", "relation", "refines"),
            ("HIER-001", "REQ-FIFO-003", "requirements/REQ-FIFO-003.json", "parent", "REQ-FIFO-003-B"),
        )
        for rule, entity, name, field, value in cases:
            with self.subTest(rule=rule):
                path = self.side / name
                original = path.read_bytes()
                duplicate = self.side / "duplicate.json"
                normal = self.cli(0, "check", "--rule", rule)
                self.assertEqual([], normal["diagnostics"])
                try:
                    if field is None:
                        duplicate.write_bytes(original)
                    else:
                        record = json.loads(original)
                        record[field] = value
                        path.write_text(json.dumps(record), "utf8")
                    diagnostics = self.cli(1, "check", "--strict", "--rule", rule)["diagnostics"]
                    self.assertTrue(any(d["ruleId"] == rule and d["entityId"] == entity
                                        and d["blocking"] for d in diagnostics), diagnostics)
                finally:
                    if field is None:
                        duplicate.unlink()
                    else:
                        path.write_bytes(original)
                self.assertEqual(normal, self.cli(0, "check", "--rule", rule))

    def test_input(self):
        source = self.side / "invalid.yaml"
        for content in ("a: 1\na: 2", "x: &x [*x]", '{"a":1,"a":2}'):
            source.write_text(content, "utf8")
            with self.assertRaises(ValueError):
                model_loader.read_object(source)
        source.unlink()
        with self.assertRaises(ValueError):
            model_loader.safe_path(self.root, "../outside")
        for name in ("../outside.json", "nested/file.json", "C:/outside.json"):
            with self.assertRaises(ValueError):
                model_loader.safe_child_file(self.side, name)
        reparse = SimpleNamespace(st_mode=stat.S_IFREG,
                                  st_file_attributes=getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400))
        with patch.object(Path, "lstat", return_value=reparse), self.assertRaises(ValueError):
            model_loader.safe_child_file(self.side, "junction.json")
        before = {x: x.stat().st_mtime_ns for x in self.root.rglob("*")}
        self.cli(0, "index", "--dry-run")
        self.assertEqual(before, {x: x.stat().st_mtime_ns for x in self.root.rglob("*")})
        expected_anchors = len(list((self.side / "anchors").glob("*.json")))
        self.assertEqual(self.cli(0, "index", "--full")["anchors"], expected_anchors)

    def test_waiver(self):
        (self.side / "traces/TR-RTL-003-A.json").unlink()
        model = model_loader.load(self.root)
        rid = "REQ-FIFO-003-A"
        record = dict(schemaVersion=1, id="WAIVE-1", kind="Waiver", owner="test", title="Regression",
                      revision=1, lifecycle="reviewed", ruleId="TRC-001", targetId=rid, reviewer="tester",
                      targetDigest=model.target_digest(rid), profileId=model.profile, reason="Fixture",
                      reviewedAt="2020-01-01T00:00:00Z", expiresAt="2021-01-01T00:00:00Z")
        baseline = self.root / "baseline.json"
        baseline.write_text(json.dumps(record), "utf8")
        expired = self.cli(1, "check", "--baseline", str(baseline))
        self.assertTrue(any(x["ruleId"] == "REV-001" for x in expired["diagnostics"]))
        record["expiresAt"] = "2099-01-01T00:00:00Z"
        baseline.write_text(json.dumps(record), "utf8")
        valid = self.cli(0, "check", "--baseline", str(baseline))
        self.assertGreater(valid["summary"]["waived"], 0)


if __name__ == "__main__":
    unittest.main()
