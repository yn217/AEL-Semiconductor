import tests  # checkout bootstrap
import json
from pathlib import Path
import shutil
import tempfile
import unittest

from tools.audit_fifo_requirement_links import PROJECT, ROOT, audit, digest


class FifoRequirementLinksTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.project = Path(self.temp.name) / "fifo"
        shutil.copytree(PROJECT / ".sael", self.project / ".sael")
        for name in ("specs/fifo.md", "rtl/sync_fifo.sv", "verif/fifo_sva.sv"):
            dest = self.project / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(PROJECT / name, dest)

    def change_record(self, kind, ident, change):
        path = self.project / ".sael" / kind / (ident + ".json")
        data = json.loads(path.read_text(encoding="utf-8"))
        change(data)
        path.write_text(json.dumps(data), encoding="utf-8")

    def test_current_ranges_and_saved_evidence(self):
        result = audit(self.project)
        self.assertEqual(result["errors"], [])
        self.assertFalse(result["functionalProof"])
        self.assertEqual(result["humanReview"], "unverified")
        saved = json.loads((ROOT / "evidence/core/fifo-requirement-links-current.json").read_text(encoding="utf-8"))
        self.assertEqual(result, saved)

    def test_wrong_implementation_link_rejected(self):
        self.change_record("traces", "TR-RTL-003-B",
                           lambda obj: obj["anchors"][1].update(anchorId="ANC-RTL-WR-MEM"))
        self.assertIn("TR-RTL-003-B: implementation linkage mismatch", audit(self.project)["errors"])

    def test_changed_property_detected_even_if_snapshot_refreshed(self):
        path = self.project / "verif/fifo_sva.sv"
        content = path.read_text(encoding="utf-8").replace(
            "rst_n && full && wr_en |-> !wr_accept",
            "rst_n && !full && wr_en |-> !wr_accept")
        path.write_text(content, encoding="utf-8")
        self.change_record("artifacts", "ART-SVA", lambda obj: obj.update(contentHash=digest(content)))
        for anchor in (self.project / ".sael/anchors").glob("*.json"):
            obj = json.loads(anchor.read_text(encoding="utf-8"))
            if obj.get("artifact") == "ART-SVA":
                obj["snapshot"]["contentHash"] = digest(content)
                anchor.write_text(json.dumps(obj), encoding="utf-8")
        self.assertIn("ANC-SVA-A-FULL-REJECT: property body mismatch", audit(self.project)["errors"])

    def test_span_cannot_be_reassigned_to_another_valid_statement(self):
        other = json.loads((self.project / ".sael/anchors/ANC-RTL-WR-MEM.json").read_text(encoding="utf-8"))
        self.change_record("anchors", "ANC-RTL-WR-PTR",
                           lambda obj: obj.update(snapshot=other["snapshot"], locator=other["locator"]))
        self.assertIn("ANC-RTL-WR-PTR: range, text or snapshot mismatch", audit(self.project)["errors"])


if __name__ == "__main__":
    unittest.main()
