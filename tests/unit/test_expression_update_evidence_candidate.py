import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from sael.core.expression_update_evidence_candidate import candidate_updates
from sael.core.expression_split import UNDEFINED


def integer(n):
    return {"type": "Int", "value": n}


class UpdateEvidenceCandidateTest(unittest.TestCase):
    def setUp(self):
        self.ctx = dict(snapshotId="S1", profileId="P1", domainRef="clkA", samplePhase="sampled")
        self.pre = dict(a=integer(1), b=integer(2))

    def writer(self, ident, target, expression, context=None):
        return dict(id=ident, target=target, expression=expression,
                    context=self.ctx if context is None else context)

    def test_all_outputs_read_same_sample(self):
        writers = [self.writer("u1", "a", "b"), self.writer("u2", "b", "a")]
        result = candidate_updates(self.pre, writers, context=self.ctx)
        self.assertEqual((result["post"]["a"], result["post"]["b"]), (integer(2), integer(1)))
        self.assertEqual(self.pre, dict(a=integer(1), b=integer(2)))
        self.assertFalse(result["approved"])

    def test_conflict_requires_scoped_source(self):
        writers = [self.writer("u1", "a", "a"), self.writer("u2", "a", "b")]
        self.assertEqual(candidate_updates(self.pre, writers, context=self.ctx)["post"]["a"], UNDEFINED)
        rule = dict(winner="u2", sourceRef="REQ-priority", context=self.ctx)
        resolved = candidate_updates(self.pre, writers, context=self.ctx, authorized_priorities={"a": rule})
        self.assertEqual(resolved["post"]["a"], integer(2))
        bad = dict(rule, context=dict(self.ctx, profileId="P2"))
        unresolved = candidate_updates(self.pre, writers, context=self.ctx, authorized_priorities={"a": bad})
        self.assertEqual(unresolved["post"]["a"], UNDEFINED)

    def test_other_domain_or_version_is_unknown(self):
        for change in (dict(domainRef="clkB"), dict(snapshotId="S2"), dict(profileId="P2")):
            with self.subTest(change=change):
                writers = [self.writer("u1", "a", "b", dict(self.ctx, **change))]
                result = candidate_updates(self.pre, writers, context=self.ctx)
                self.assertEqual((result["status"], result["post"]), ("unknown", None))


if __name__ == "__main__":
    unittest.main()
