"""M2-EXP03 (#75): per-ID target version, execution evidence and unmet reasons for EXP-AT-07 / EXP-AT-09.

Candidate evidence only: the behaviour is covered by tests/test_source_completeness.py. Independent review,
browser checks and formal acceptance are not performed here and stay recorded as unmet.
"""
import copy
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]
MAP = ROOT / "tests/contracts/m2-combination-acceptance-map.json"
IDS = ("EXP-AT-07", "EXP-AT-09")
EVIDENCE = "tests/unit/test_source_completeness.py"


def load_map():
    return json.loads(MAP.read_text(encoding="utf8"))


def record_problems(entry, version):
    problems = []
    if entry.get("targetVersion") != version:
        problems.append("targetVersion")
    evidence = entry.get("evidence")
    if not isinstance(evidence, str) or not (ROOT / evidence).is_file():
        problems.append("evidence")
    for field in ("executionEvidence", "unmetReason"):
        value = entry.get(field)
        if not isinstance(value, str) or not value.strip():
            problems.append(field)
    if entry.get("verification") != "partial":
        problems.append("verification")
    return problems


def count_tests(module):
    directory = str((ROOT / EVIDENCE).parent)
    return unittest.TestLoader().discover(directory, pattern=module, top_level_dir=directory).countTestCases()


class ExpAcceptanceRecordTests(unittest.TestCase):
    def setUp(self):
        self.data = load_map()
        self.version = self.data["version"]
        self.entries = {row["id"]: row for row in self.data["entries"]}

    def test_exp_at_07_and_09_name_target_version_evidence_and_unmet_reasons(self):
        for entry_id in IDS:
            with self.subTest(id=entry_id):
                self.assertEqual(record_problems(self.entries[entry_id], self.version), [])

    def test_execution_evidence_matches_the_counted_tests(self):
        count = count_tests("test_source_completeness.py")
        self.assertGreater(count, 0)
        for entry_id in IDS:
            with self.subTest(id=entry_id):
                text = self.entries[entry_id]["executionEvidence"]
                self.assertIn("python -m unittest discover -s tests -p test_source_completeness.py", text)
                self.assertIn(f"{count} tests OK", text)
                self.assertEqual(self.entries[entry_id]["evidence"], EVIDENCE)

    def test_formal_acceptance_stays_unmet_in_the_record(self):
        for entry_id in IDS:
            with self.subTest(id=entry_id):
                self.assertNotEqual(self.entries[entry_id]["verification"], "accepted")
                self.assertIn("independent review", self.entries[entry_id]["unmetReason"])

    def test_missing_or_blank_fields_are_reported(self):
        base = self.entries["EXP-AT-07"]
        for field in ("targetVersion", "evidence", "executionEvidence", "unmetReason"):
            with self.subTest(field=field):
                broken = copy.deepcopy(base)
                del broken[field]
                self.assertIn(field, record_problems(broken, self.version))
        blank = dict(base, unmetReason="   ", executionEvidence="")
        self.assertEqual(set(record_problems(blank, self.version)), {"executionEvidence", "unmetReason"})

    def test_wrong_version_missing_file_or_not_partial_is_reported(self):
        base = self.entries["EXP-AT-09"]
        self.assertEqual(record_problems(dict(base, targetVersion="0.91"), self.version), ["targetVersion"])
        self.assertEqual(record_problems(dict(base, evidence="tests/no_such_file.py"), self.version), ["evidence"])
        self.assertEqual(record_problems(dict(base, verification="not_run"), self.version), ["verification"])
        self.assertEqual(record_problems(dict(base, verification="accepted"), self.version), ["verification"])


if __name__ == "__main__":
    unittest.main()
