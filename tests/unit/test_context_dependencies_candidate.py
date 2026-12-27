from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests"))
from candidates.context_dependencies import pin_context, freshness


class ContextDependenciesTest(unittest.TestCase):
    def test_only_used_input_changes_invalidate_candidate(self):
        digests = {"rtl:range": "r1", "log:run": "l1", "unrelated": "u1"}
        candidate = pin_context("C", "S1", ["rtl:range", "log:run"], digests)
        self.assertNotIn("unrelated", candidate["dependencies"])
        self.assertEqual(freshness(candidate, dict(digests, unrelated="u2"))["state"], "fresh")
        changed = freshness(candidate, dict(digests, **{"log:run": "l2"}))
        self.assertEqual((changed["state"], changed["changed"]), ("stale", ["log:run"]))
        self.assertEqual(freshness(candidate, {})["state"], "unknown")
