import csv
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import model_loader
import review_export


class ReviewExportTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.model = model_loader.load(ROOT / "examples/sync_fifo")

    def test_scoped_pack_and_formats(self):
        data = review_export.pack(self.model, ["REQ-FIFO-003-A"])
        self.assertEqual([r["id"] for r in data["requirements"]], ["REQ-FIFO-003-A"])
        self.assertTrue(data["links"])
        self.assertTrue(all(r["requirementId"] == "REQ-FIFO-003-A" for r in data["verification"]))
        self.assertEqual(json.loads(review_export.render(data, "json")), data)
        self.assertIn("SAEL", review_export.render(data, "html"))
        self.assertIn("SAEL", review_export.render(data, "markdown"))
        rows = list(csv.reader(io.StringIO(review_export.render(data, "csv"))))
        self.assertTrue(all(len(row) == len(rows[0]) for row in rows))
        self.assertTrue(any(row[2] == "trace" for row in rows[1:]))
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "review.json"
            review_export.write(path, data, "json")
            with self.assertRaises(FileExistsError):
                review_export.write(path, data, "json")

    def test_scope_pinned_and_reconciled(self):
        data = review_export.pack(self.model, ["REQ-FIFO-003-A"])
        req = self.model.records["REQ-FIFO-003-A"]
        self.assertEqual(data["scope"]["requirementRevisions"], {"REQ-FIFO-003-A": req["revision"]})
        self.assertEqual(data["exportStatus"], "generated")
        self.assertEqual(data["approvalStatus"], "not_approved_by_export")
        self.assertEqual(data["requirements"][0]["statement"], req["statement"])
        j, c = review_export.render(data, "json"), review_export.render(data, "csv")
        result = review_export.reconcile(j, c)
        self.assertTrue(result["match"], result)
        for u in data["unresolved"]:
            self.assertIn(u["id"], c + j)

    def test_reconcile_rejects_changed_requirement_revision(self):
        import csv
        import io
        model = self.model
        data = review_export.pack(model, ["REQ-FIFO-003-A"])
        j = review_export.render(data, "json")
        rows = list(csv.reader(io.StringIO(review_export.render(data, "csv"))))
        header = rows[0]
        row = next(r for r in rows[1:] if r[header.index("recordType")] == "requirement")
        row[header.index("revision")] = "stale"
        out = io.StringIO(newline="")
        csv.writer(out).writerows(rows)
        self.assertIn("revision", review_export.reconcile(j, out.getvalue())["differences"])

    def test_reconcile_detects_dropped_row(self):
        data = review_export.pack(self.model, ["REQ-FIFO-003-A"])
        j, c = review_export.render(data, "json"), review_export.render(data, "csv")
        lines = [l for l in c.splitlines(True) if ",trace," not in l]
        result = review_export.reconcile(j, "".join(lines))
        self.assertFalse(result["match"])
        self.assertIn("trace", result["differences"])

    def test_reconcile_detects_unresolved_and_version_changes(self):
        data = review_export.pack(self.model, ["REQ-FIFO-003-A"])
        j, c = review_export.render(data, "json"), review_export.render(data, "csv")
        without = "".join(line for line in c.splitlines(True) if ",unresolved," not in line)
        self.assertIn("unresolved", review_export.reconcile(j, without)["differences"])
        changed = c.replace(data["snapshotId"], "old-snapshot", 1)
        self.assertIn("version", review_export.reconcile(j, changed)["differences"])

    def test_unknown_requirement_rejected(self):
        with self.assertRaises(ValueError):
            review_export.pack(self.model, ["REQ-MISSING"])

    def test_csv_review_status_and_duplicate_rows_are_reconciled(self):
        data = review_export.pack(self.model, ["REQ-FIFO-003-A"])
        rows = list(csv.reader(io.StringIO(review_export.render(data, "csv"))))
        header = rows[0]
        req = next(row for row in rows[1:] if row[header.index("recordType")] == "requirement")
        self.assertEqual(req[header.index("review")], data["requirements"][0]["review"])
        self.assertEqual(req[header.index("approvalStatus")], "not_approved_by_export")
        self.assertTrue(any(item["kind"] == "verification" for item in data["unresolved"]))
        req[header.index("review")] = "approved-by-export"
        rows.append(req[:])
        out = io.StringIO(newline="")
        csv.writer(out).writerows(rows)
        result = review_export.reconcile(review_export.render(data, "json"), out.getvalue())
        self.assertFalse(result["match"])
        self.assertIn("rows", result["differences"])


if __name__ == "__main__":
    unittest.main()
