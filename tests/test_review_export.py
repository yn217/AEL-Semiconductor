import csv
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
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

    def test_unknown_requirement_rejected(self):
        with self.assertRaises(ValueError):
            review_export.pack(self.model, ["REQ-MISSING"])


if __name__ == "__main__":
    unittest.main()
