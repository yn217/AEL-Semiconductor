import tempfile
import unittest

import workflow_progress as progress


class WorkflowProgressTest(unittest.TestCase):
    def test_version_scope_and_evidence(self):
        with tempfile.TemporaryDirectory() as root:
            self.assertEqual(progress.read(root, "s1", "p", "SC-01")["version"], 0)
            with self.assertRaises(ValueError):
                progress.write(root, "s1", "p", "SC-01", 0, "COMPLETE", "done", [])
            progress.write(root, "s1", "p", "SC-01", 0, "COMPLETE", "done", ["REF-1"])
            with self.assertRaises(ValueError):
                progress.write(root, "s1", "p", "SC-01", 0, "BLOCKED", "conflict", [])
            self.assertEqual(progress.read(root, "s1", "p", "SC-01")["state"], "COMPLETE")
            self.assertEqual(progress.read(root, "s2", "p", "SC-01")["version"], 0)
