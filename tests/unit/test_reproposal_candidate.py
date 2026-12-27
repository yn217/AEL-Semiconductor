from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests"))
from candidates.reproposal import classify_reproposal


class ReproposalTest(unittest.TestCase):
    def test_rejected_deferred_and_changed_candidates_are_distinct(self):
        old = dict(id="D1", scope="P", semanticDigest="a", reason="unsafe", disposition="rejected")
        new = dict(id="D2", scope="P", semanticDigest="a", reason="retry")
        self.assertEqual(classify_reproposal(old, new), "repeat")
        new["semanticDigest"] = "b"
        self.assertEqual(classify_reproposal(old, new), "needs_context")
        new.update(supersedesRef="D1", evidenceRefs=["E1"])
        self.assertEqual(classify_reproposal(old, new), "reproposal_pending_review")
        self.assertEqual(old["disposition"], "rejected")
        self.assertEqual(classify_reproposal(dict(old, disposition="deferred"), new), "reproposal_pending_review")
