from copy import deepcopy
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from source_identity import Conflict, SourceLedger, element, manifest_digest, match_revisions
from source_identity_import import registered_manifest_digest, structure_elements


class SourceIdentityIntegrityTests(unittest.TestCase):
    def test_proposed_parent_cannot_confirm_keyed_child(self):
        old = [element("p", "SECTION", "old section", {}, key="S"),
               element("a", "PARAGRAPH", "same", {}, parent="p", key="A")]
        new = [element("q", "SECTION", "changed section", {}, key="S"),
               element("b", "PARAGRAPH", "same", {}, parent="q", key="A")]
        matches = match_revisions(old, new)
        self.assertEqual([m["decision"] for m in matches], ["PROPOSED", "PROPOSED"])

    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.ledger = SourceLedger(Path(self.tmp.name) / "ledger.db")
        self.addCleanup(self.ledger.close)

    def test_preview_entries_cannot_be_rewritten_before_commit(self):
        old = [element("a", "PARAGRAPH", "original", {"page": 1})]
        old_rev = ("A", manifest_digest(old))
        self.ledger.commit(self.ledger.preview("D", old_rev, old, "hash-a"), old, "hash-a")
        new = [element("b", "PARAGRAPH", "changed", {"page": 2})]
        revision = ("B", manifest_digest(new))
        preview = self.ledger.preview("D", revision, new, "hash-b", old_rev)
        forged = deepcopy(preview)
        forged["entries"][0]["decision"] = "AUTO_CONFIRMED"
        with self.assertRaises(Conflict):
            self.ledger.commit(forged, new, "hash-b")
        altered = deepcopy(new)
        altered[0]["text"] = "unreviewed text"
        with self.assertRaises(Conflict):
            self.ledger.commit(preview, altered, "hash-b")
        self.assertIsNone(self.ledger.revision("D", *revision))

    def test_parser_settings_change_manifest_and_legacy_lookup_is_bound(self):
        manifest = dict(documentId="D", revisionId="A", parserVersion="v1", source={"hash": "hash"},
                        elements=[dict(localId="p", kind="PARAGRAPH", text="same", locator={"page": 1})])
        first = structure_elements(manifest)
        other = structure_elements(dict(manifest, parserVersion="v2"))
        self.assertNotEqual(manifest_digest(first), manifest_digest(other))
        configured = structure_elements(dict(manifest, parserSettings={"mode": "alternate"}))
        self.assertNotEqual(manifest_digest(first), manifest_digest(configured))
        legacy_elements = [{k: v for k, v in e.items() if k != "parser_binding"} for e in first]
        legacy = manifest_digest(legacy_elements)
        preview = self.ledger.preview("D", ("A", legacy), legacy_elements, "hash")
        self.ledger.commit(preview, legacy_elements, "hash", parser_digest="v1")
        self.assertEqual(registered_manifest_digest(self.ledger.db, manifest), legacy)
        self.assertNotEqual(registered_manifest_digest(self.ledger.db, dict(manifest, parserVersion="v2")), legacy)
        self.assertNotEqual(registered_manifest_digest(self.ledger.db, dict(manifest, parserSettings={"mode": "alternate"})), legacy)

    def test_invalid_neighbor_cycles_and_reused_key_context_are_held(self):
        cyclic = [element("a", "PARAGRAPH", "a", {}, next="b"),
                  element("b", "PARAGRAPH", "b", {}, next="a")]
        with self.assertRaises(Conflict):
            match_revisions(cyclic, [])
        old = [element("p", "SECTION", "FIFO-A", {}),
               element("a", "PARAGRAPH", "same", {}, parent="p", key="REQ-1")]
        new = [element("q", "SECTION", "FIFO-B", {}),
               element("b", "PARAGRAPH", "same", {}, parent="q", key="REQ-1")]
        match = next(e for e in match_revisions(old, new) if e["from"] == ["a"])
        self.assertEqual(match["decision"], "PROPOSED")

    def test_reused_revision_cannot_change_hash_or_skip_source_recheck(self):
        a = [element("a", "PARAGRAPH", "one", {})]
        b = [element("b", "PARAGRAPH", "two", {})]
        rev = ("A", manifest_digest(a))
        preview = self.ledger.preview("D", rev, a, "hash-a")
        self.ledger.commit(preview, a, "hash-a")
        with self.assertRaises(Conflict):
            self.ledger.commit(self.ledger.preview("D", ("A", manifest_digest(b)), b, "hash-b"), b, "hash-b")
        with self.assertRaises(Conflict):
            self.ledger.commit(preview, a, lambda: "changed")


if __name__ == "__main__":
    unittest.main()
