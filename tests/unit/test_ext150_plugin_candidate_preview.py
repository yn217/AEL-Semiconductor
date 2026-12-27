import importlib.util
import json
from pathlib import Path
import unittest

path = Path(__file__).resolve().parents[2] / "tools" / "ext150_plugin_candidate_preview.py"
spec = importlib.util.spec_from_file_location("ext150_plugin_candidate_preview", path)
preview = importlib.util.module_from_spec(spec)
spec.loader.exec_module(preview)


class PluginCandidatePreviewTest(unittest.TestCase):
    def test_candidate_and_rejections(self):
        outcomes = preview.run_fixture()
        candidate = outcomes["valid"]["candidate"]
        self.assertEqual((candidate["pluginId"], candidate["pluginVersion"], candidate["snapshotId"]),
                         ("ael.analyzer.cdc", "1.0.0", "SNAPSHOT-00231"))
        self.assertEqual(candidate["state"], "candidate")
        self.assertIsNone(candidate["approval"])
        self.assertEqual(json.loads(candidate["rawResponse"])["results"], candidate["results"])
        self.assertEqual({k: v["rejected"] for k, v in outcomes.items() if k != "valid"}, {
            "invalid-type": "INVALID_TYPE", "old-version": "VERSION_MISMATCH",
            "old-snapshot": "SNAPSHOT_MISMATCH", "undeclared": "UNDECLARED_CAPABILITY",
            "duplicate-key": "INVALID_JSON", "direct-write": "UNKNOWN_FIELD",
        })


if __name__ == "__main__":
    unittest.main()
