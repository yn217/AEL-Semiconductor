import unittest
from sael.analysis.memory_exploration_preview import preview_memory


class MemoryPreviewTests(unittest.TestCase):
    def test_scoped_candidates_and_unknowns(self):
        spec = dict(depth=16, width=8, snapshot="S", profile="P", sourceAnchors=["A"],
                    byteMask=True, bankCount=2, ports=[dict(id="r", kind="r"), dict(id="w", kind="w")])
        options = dict(snapshot_id="S", profile_id="P", table_id="T", known_obligation_ids=set())
        result = preview_memory(spec, **options)
        self.assertEqual(result["status"], "candidate")
        self.assertFalse(result["verified"])
        cells = {c["category"]: c for c in result["cells"]}
        self.assertEqual(cells["read_write"]["status"], "unexplored")
        self.assertEqual(cells["ecc_scrub_write"]["status"], "unknown")
        self.assertTrue(all(not r["verified"] for r in result["rows"]))
        self.assertEqual(preview_memory(spec, **dict(options, profile_id="other"))["status"], "stale")
