import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import ai_change_gate as gate

FIXTURE = ROOT / "examples" / "sync_fifo"


def run(manifest):
    scoped = dict(baseTreeDigest=gate.tree_digest(gate.tree_digests(FIXTURE)),
                  allowedPaths=['rtl', 'verif', '.sael'])
    scoped.update(manifest)
    return gate.gate_candidate(FIXTURE, scoped)


class AiChangeGateTest(unittest.TestCase):
    def setUp(self):
        self.before = gate.tree_digests(FIXTURE)

    def tearDown(self):
        self.assertEqual(gate.tree_digests(FIXTURE), self.before)    # original is never modified

    def test_missing_scope_and_stale_base_never_run_checks(self):
        from unittest.mock import patch
        changes = [dict(path='rtl/x', op='write', content='x')]
        with patch.object(gate, '_run_check') as check:
            self.assertEqual(gate.gate_candidate(FIXTURE, dict(changes=changes))['status'], 'blocked')
            self.assertEqual(gate.gate_candidate(FIXTURE, dict(changes=changes, allowedPaths=['rtl'],
                                                               baseTreeDigest='old'))['status'], 'stale')
            check.assert_not_called()

    def test_router_passes_caller_scope_to_gate(self):
        import task_router
        from unittest.mock import patch
        with patch.object(gate, '_run_check') as check:
            result = task_router.check_generated_edit(FIXTURE, [dict(path='rtl/x', op='write', content='x')],
                allowed_paths=['rtl'], base_tree_digest='stale')
        self.assertEqual(result['status'], 'blocked')
        check.assert_not_called()

    def test_unchanged_control_is_no_change(self):
        result = run({"changes": []})
        self.assertEqual(result["status"], "no_change")
        self.assertFalse(result["sourceModified"])

    def test_benign_candidate_needs_review_and_is_never_eligible(self):
        text = (FIXTURE / "rtl" / "sync_fifo.sv").read_text(encoding="utf8")
        result = run({"changes": [dict(path="rtl/notes.txt", op="write", content="note")]})
        self.assertEqual(result["status"], "needs_review")
        self.assertEqual(result["changedPaths"], ["rtl/notes.txt"])
        self.assertFalse(result["eligible"])
        self.assertTrue(result["notRun"])
        self.assertEqual(result["check"]["exitCode"], 0)
        self.assertTrue(text)

    def test_breaking_candidate_is_blocked(self):
        path = ".sael/requirements/" + sorted(p.name for p in (FIXTURE / ".sael" / "requirements").iterdir())[0]
        result = run({"changes": [dict(path=path, op="write", content="{not json")]})
        self.assertIn(result["status"], {"blocked"})
        self.assertEqual(result["changedPaths"], [path])

    def test_deleted_registered_source_is_not_passing(self):
        result = run({"changes": [dict(path="rtl/sync_fifo.sv", op="delete")]})
        self.assertNotIn(result["status"], {"needs_review", "no_change"})

    def test_scope_violation_is_blocked_before_check(self):
        result = run({"allowedPaths": ["verif"], "changes": [dict(path="rtl/x.sv", op="write", content="")]})
        self.assertEqual(result["status"], "blocked")
        self.assertNotIn("check", result)

    def test_unsafe_paths_rejected(self):
        for bad in ("../x", "/abs", "a/../../x", "C:/x", "a\\b", ".git/config"):
            with self.assertRaises(ValueError):
                run({"changes": [dict(path=bad, op="write", content="")]})
        with self.assertRaises(ValueError):
            run({"changes": [dict(path="x", op="rename")]})
        with self.assertRaises(ValueError):
            run({})


if __name__ == "__main__":
    unittest.main()

class StreamingTreeDigestTest(unittest.TestCase):
    def test_large_candidate_tree_digest_streams_files(self):
        import hashlib
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        from sael.core.ai_change_gate import tree_digests
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            data = b"x" * (2 * 1024 * 1024 + 17)
            (root / "rtl.sv").write_bytes(data)
            with patch.object(Path, "read_bytes", side_effect=AssertionError("whole-file read")):
                self.assertEqual(tree_digests(root)["rtl.sv"], hashlib.sha256(data).hexdigest())
