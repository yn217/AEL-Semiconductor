"""DEV-007 / AT-013,017: abnormal canonical records are rejected with diagnostic IDs; the canonical fixture is accepted."""
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import model_loader

FIXTURE = ROOT / "examples" / "sync_fifo"


class ModelLoaderAbnormalTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.project = Path(self.temp.name) / "sync_fifo"
        shutil.copytree(FIXTURE, self.project)
        self.sael = self.project / ".sael"

    def edit(self, relative, change):
        path = self.sael / relative
        data = json.loads(path.read_text(encoding="utf8"))
        change(data)
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf8")

    def diagnostics(self):
        model = model_loader.load(self.project)
        return model, [(d["ruleId"], d["entityId"], d["severity"]) for d in model.diagnostics]

    def test_canonical_fixture_is_accepted(self):
        model, diags = self.diagnostics()
        self.assertEqual([], [d for d in diags if d[0] in {"SCH-001", "ID-001", "HIER-001", "VP-001"}])
        self.assertIn("VP-FIFO-001-01", model.records)
        self.assertEqual(1, model.records["VP-FIFO-001-01"]["revision"])

    def test_missing_expected_value(self):
        self.edit("patterns/VP-FIFO-001-01.json", lambda d: d["expected"][0].pop("expected"))
        _, diags = self.diagnostics()
        self.assertIn(("VP-001", "VP-FIFO-001-01", "error"), diags)
        self.assertIn("SCH-001", {d[0] for d in diags})

    def test_missing_observables(self):
        self.edit("patterns/VP-FIFO-001-01.json", lambda d: d["expected"][1].pop("observables"))
        _, diags = self.diagnostics()
        self.assertIn(("VP-001", "VP-FIFO-001-01", "error"), diags)

    def test_empty_expected_list(self):
        self.edit("patterns/VP-FIFO-001-01.json", lambda d: d.update(expected=[]))
        _, diags = self.diagnostics()
        self.assertIn(("VP-001", "VP-FIFO-001-01", "error"), diags)

    def test_duplicate_record_id(self):
        shutil.copy(self.sael / "requirements/REQ-FIFO-002.json", self.sael / "requirements/REQ-FIFO-002-copy.json")
        model, diags = self.diagnostics()
        self.assertIn(("ID-001", "REQ-FIFO-002", "error"), diags)
        self.assertNotIn("REQ-FIFO-002", model.records)

    def test_duplicate_field_id_inside_pattern(self):
        self.edit("patterns/VP-FIFO-001-01.json", lambda d: d["expected"][1].update(id="CP-01"))
        _, diags = self.diagnostics()
        self.assertIn("ID-001", {d[0] for d in diags if d[1] == "VP-FIFO-001-01"})

    def test_type_mismatch(self):
        self.edit("requirements/REQ-FIFO-002.json", lambda d: d.update(revision="one"))
        model, diags = self.diagnostics()
        self.assertIn(("SCH-001", ".sael/requirements/REQ-FIFO-002.json", "error"), diags)
        self.assertNotIn("REQ-FIFO-002", model.records)

    def test_unknown_reference(self):
        self.edit("requirements/REQ-FIFO-002.json", lambda d: d.update(parent="REQ-NOPE"))
        _, diags = self.diagnostics()
        self.assertIn(("REF-001", "REQ-FIFO-002", "error"), diags)

    def test_dangling_trace_is_not_a_navigable_candidate(self):
        import reviews
        from sael.server.app import display_records
        from sael.server.browse import BrowseIndex
        self.edit("traces/TR-RTL-002.json", lambda d: d["to"].update(id="ART-MISSING"))
        model, diags = self.diagnostics()
        self.assertIn(("REF-001", "TR-RTL-002", "error"), diags)
        self.assertNotIn("TR-RTL-002", model.valid_traces)
        state = reviews.describe(model, model.records["TR-RTL-002"])
        self.assertEqual(state["reviewState"], "invalid")
        self.assertFalse(state["canApprove"])
        index = BrowseIndex(display_records(model))
        page = index.trace_dock_page(model.records["TR-RTL-002"]["from"]["id"],
                                     state="invalid", query="ART-MISSING")
        self.assertGreater(page["total"], 0)
        self.assertTrue(all(item["trace"]["id"] == "TR-RTL-002" for item in page["items"]))

    def test_inclusion_cycle(self):
        self.edit("requirements/REQ-FIFO-001.json", lambda d: d.update(parent="REQ-FIFO-002"))
        self.edit("requirements/REQ-FIFO-002.json", lambda d: d.update(parent="REQ-FIFO-001"))
        _, diags = self.diagnostics()
        self.assertIn("HIER-001", {d[0] for d in diags})


if __name__ == "__main__":
    unittest.main()
