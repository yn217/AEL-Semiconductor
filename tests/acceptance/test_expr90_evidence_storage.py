"""SYS-90-03/04: protect source data and preserve replayable oracle evidence."""
import importlib.util
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

path = Path(__file__).resolve().parents[2] / "tools" / "expr90_acceptance_evidence.py"
spec = importlib.util.spec_from_file_location("expr90_acceptance_evidence", path)
evidence = importlib.util.module_from_spec(spec)
spec.loader.exec_module(evidence)


class ExpressionEvidenceStorageTest(unittest.TestCase):
    def test_evaluation_and_report_do_not_modify_source_or_database(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "spec.md"
            source.write_text("REQ-1: 255 + 1 = 256\n", encoding="utf-8")
            db = Path(tmp) / "index.db"
            with sqlite3.connect(db) as connection:
                connection.execute("CREATE TABLE requirements (id TEXT PRIMARY KEY)")
                connection.execute("INSERT INTO requirements VALUES ('REQ-1')")
            connection.close()
            before = (source.read_bytes(), db.read_bytes())
            for text, cancel, expected in (("1 + 2", False, "value"),
                                           ("5 / 0", False, "error"),
                                           ("8'hff + 8'h01", False, "unsupported"),
                                           ("1 + 2", True, "cancelled")):
                result = evidence.evaluate_condition(text, cancelled=lambda: cancel)
                self.assertEqual(result["status"], expected)
            report = evidence.run_oracle()
            output = Path(tmp) / "report.json"
            evidence.save_new(output, report)
            self.assertEqual(json.loads(output.read_text(encoding="utf-8")), report)
            self.assertTrue(all(c["verdict"] == "pass" for c in report["cases"]))
            for protected in (source, db, output):
                with self.assertRaises(FileExistsError):
                    evidence.save_new(protected, report)
            self.assertEqual((source.read_bytes(), db.read_bytes()), before)

    def test_no_execution_cannot_pass(self):
        case = {"expected": {"status": "value", "value": "2"}}
        self.assertEqual(evidence.oracle_verdict(case, None), "not_run")
        self.assertEqual(evidence.oracle_verdict(case, {"status": "value"}), "not_run")


if __name__ == "__main__":
    unittest.main()
