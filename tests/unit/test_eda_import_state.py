"""Import previews and historical evidence must not become current judgments."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import eda_adapter as adapter
from unit.test_eda_adapter import CTX, IMPORT_CAP, make


class ImportStateTests(unittest.TestCase):
    def test_preview_cannot_be_current_and_does_not_write(self):
        manifest, files = make("delay,1,ns,top.u,REQ-1\n")
        store = {}
        preview = adapter.import_report(manifest, files, IMPORT_CAP, CTX, store, dry_run=True)
        self.assertEqual(store, {})
        self.assertEqual(adapter.judgment(preview, CTX), "unknown")
        committed = adapter.import_report(manifest, files, IMPORT_CAP, CTX, store)
        self.assertEqual(adapter.judgment(committed, CTX), "current")
        replay = adapter.import_report(manifest, files, IMPORT_CAP, CTX, store, dry_run=True)
        self.assertTrue(replay["replayed"])
        self.assertEqual(adapter.judgment(replay, CTX), "unknown")
        self.assertFalse(store["r1"]["result"]["dryRun"])

    def test_returned_records_cannot_modify_committed_or_replayed_evidence(self):
        manifest, files = make("delay,1,ns,top.u,REQ-1\n")
        store = {}
        result = adapter.import_report(manifest, files, IMPORT_CAP, CTX, store)
        result["records"][0]["rawLocator"]["line"] = 999
        replay = adapter.import_report(manifest, files, IMPORT_CAP, CTX, store)
        self.assertEqual(replay["records"][0]["rawLocator"]["line"], 2)
        replay["records"].clear()
        self.assertEqual(len(store["r1"]["result"]["records"]), 1)

    def test_historical_and_unknown_scopes(self):
        manifest, files = make("delay,1,ns,top.u,REQ-1\n")
        result = adapter.import_report(manifest, files, IMPORT_CAP, CTX, {})
        self.assertEqual(adapter.judgment(result, dict(CTX, snapshotId="old")), "history")
        self.assertEqual(adapter.judgment(result, dict(CTX, profileId="other")), "history")
        self.assertEqual(adapter.judgment(result, dict(CTX, compileDigest="other")), "history")
        self.assertEqual(adapter.judgment(result, dict(CTX, compileDigest=None)), "unknown")
        self.assertEqual(adapter.judgment(result, {}), "unknown")


if __name__ == "__main__":
    unittest.main()
