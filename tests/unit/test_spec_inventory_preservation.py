import hashlib
from pathlib import Path
import sys
from threading import Barrier
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import spec_inventory as inventory


class InventoryPreservationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "specs").mkdir()
        self.source = self.root / "specs" / "source.md"
        self.ledger = self.root / "ledger"

    def tearDown(self):
        self.tmp.cleanup()

    def run_inventory(self, **kwargs):
        return inventory.run(self.root, ledger_dir=self.ledger, **kwargs)

    def test_parser_failure_keeps_completed_units_and_resumes(self):
        self.source.write_text("requirement\n" * 501, encoding="utf8")
        original = inventory._process_units

        def fail_after_first(*args, **kwargs):
            for number, result in original(*args, **kwargs):
                if number == 2:
                    raise OSError("fixture read failed")
                yield number, result

        with patch.object(inventory, "_process_units", fail_after_first):
            first = self.run_inventory()["documents"][0]
        self.assertEqual(first["status"], "PARTIAL")
        self.assertEqual([u["status"] for u in first["units"]], ["EXTRACTED", "FAILED"])
        resumed = self.run_inventory()["documents"][0]
        self.assertEqual(resumed["status"], "IMPORTED")
        self.assertEqual([u["status"] for u in resumed["units"]], ["EXTRACTED", "EXTRACTED"])

    def test_parallel_inspection_preserves_order_and_bounds_workers(self):
        barrier = Barrier(2, timeout=5)
        def inspect(root, path, cancel_event):
            barrier.wait()
            return {"path": path}
        with patch.object(inventory, "inspect", inspect):
            result = inventory.inspect_many(self.root, ["b", "a", "d", "c"], workers=2)
        self.assertEqual([r["path"] for r in result], ["b", "a", "d", "c"])
        with self.assertRaises(ValueError):
            inventory.inspect_many(self.root, [], workers=0)

    def test_reference_resolution_requires_matching_revision_and_source(self):
        docs = [dict(documentId="D", relativePath="a.md", revisionId="REV-A",
                     sha256="a" * 64, status="IMPORTED")]
        refs = [dict(fromPath="a.md", relativePath="a.md", version="REV-A"),
                dict(fromPath="a.md", relativePath="a.md", version="REV-B"),
                dict(fromPath="missing.md", relativePath="a.md")]
        listed, unresolved = inventory.resolve_references(refs, docs)
        self.assertEqual([r["status"] for r in listed], ["RESOLVED", "UNRESOLVED", "UNRESOLVED"])
        self.assertEqual(len(unresolved), 2)

    def test_changed_original_is_stale_and_pinned_revision_survives(self):
        old = b"original\n" * 600
        self.source.write_bytes(old)
        digest = hashlib.sha256(old).hexdigest()
        original_process = inventory.process_units

        def change_during_processing(*args, **kwargs):
            for item in original_process(*args, **kwargs):
                self.source.write_bytes(b"new revision")
                yield item

        with patch.object(inventory, "process_units", change_during_processing):
            first = self.run_inventory()["documents"][0]
        self.assertEqual(first["status"], "STALE")
        self.assertEqual((self.ledger / first["archivePath"]).read_bytes(), old)
        second = self.run_inventory()
        self.assertEqual(second["documents"][0]["status"], "IMPORTED")
        self.assertEqual(second["history"][0]["sha256"], digest)
        self.source.write_bytes(b"third revision")
        third = self.run_inventory()
        self.assertEqual(len(third["history"]), 2)
        self.assertEqual(len(self.run_inventory()["history"]), 2)

    def test_corrupted_archive_cannot_be_reused(self):
        self.source.write_bytes(b"original")
        doc = self.run_inventory()["documents"][0]
        (self.ledger / doc["archivePath"]).write_bytes(b"tampered")
        again = self.run_inventory()["documents"][0]
        self.assertEqual(again["status"], "BLOCKED")
        self.assertIn("ARCHIVE_ERROR", [d["code"] for d in again["diagnostics"]])
        self.assertEqual(self.source.read_bytes(), b"original")

    def test_alias_reuses_units_and_dry_run_creates_no_archive(self):
        self.source.write_bytes(b"same")
        (self.root / "specs" / "alias.md").write_bytes(b"same")
        self.run_inventory(dry_run=True)
        self.assertFalse(self.ledger.exists())
        report = self.run_inventory()
        self.assertEqual([d["status"] for d in report["documents"]], ["IMPORTED", "IMPORTED"])
        self.assertNotEqual(*[d["documentId"] for d in report["documents"]])
        self.assertEqual(len((self.ledger / inventory.UNITS).read_text().splitlines()), 1)

    def test_revision_id_collision_never_reuses_other_bytes(self):
        self.source.write_bytes(b"first")
        (self.root / "specs" / "other.md").write_bytes(b"second")
        inspect = inventory.inspect

        def collide(*args, **kwargs):
            record = inspect(*args, **kwargs)
            record["revisionId"] = "REV-COLLISION"
            return record

        with patch.object(inventory, "inspect", collide):
            docs = self.run_inventory()["documents"]
        self.assertTrue(all(d["status"] == "BLOCKED" for d in docs))
        self.assertTrue(all("REVISION_ID_CONFLICT" in [x["code"] for x in d["diagnostics"]] for d in docs))
        self.assertFalse((self.ledger / inventory.UNITS).exists())

    def test_utf16_entity_and_unsafe_archive_are_blocked(self):
        xml = '<!DOCTYPE d [<!ENTITY e "v">]><d>&e;</d>'
        with zipfile.ZipFile(self.root / "specs" / "entity.docx", "w") as archive:
            archive.writestr("word/document.xml", xml.encode("utf-16"))
        with zipfile.ZipFile(self.root / "specs" / "escape.docx", "w") as archive:
            archive.writestr("word/document.xml", "<document/>")
            archive.writestr("../outside", "x")
        docs = self.run_inventory()["documents"]
        self.assertEqual([d["status"] for d in docs], ["BLOCKED", "BLOCKED"])
        self.assertEqual([d["diagnostics"][0]["code"] for d in docs], ["XML_ENTITY", "UNSAFE_ARCHIVE"])


if __name__ == "__main__":
    unittest.main()
