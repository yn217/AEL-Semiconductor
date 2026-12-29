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

    def test_target_records_are_isolated_and_versioned(self):
        with tempfile.TemporaryDirectory() as root:
            a = '[null,"REQ-1",null,null]'
            b = '[null,"REQ-2",null,null]'
            progress.write(root, "s", "p", "SC-01", 0, "BLOCKED", "review", [], target=a)
            self.assertEqual(progress.read(root, "s", "p", "SC-01", target=a)["version"], 1)
            self.assertEqual(progress.read(root, "s", "p", "SC-01", target=b)["version"], 0)
            self.assertEqual(progress.read(root, "s", "p", "SC-01")["version"], 0)
            with self.assertRaises(ValueError):
                progress.write(root, "s", "p", "SC-01", 0, "BLOCKED", "stale", [], target=a)
            with self.assertRaises(ValueError):
                progress.read(root, "s", "p", "SC-01", target='[1]')
