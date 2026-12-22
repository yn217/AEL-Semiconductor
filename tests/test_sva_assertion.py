from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import sva_assertion as sa


def inst(kind="assert", ref="i1"):
    return dict(kind=kind, instanceRef=ref, profileId="p")


def summ(ref="i1", **kw):
    base = dict(assertionInstanceRef=ref, attemptCount=5, nonvacuousPassCount=5, vacuousCount=0,
                failCount=0, disabledCount=0, pendingCount=0, snapshot="s1", profileId="p")
    base.update(kw)
    return base


class SvaAssertionTests(unittest.TestCase):
    def st(self, kind="assert", **kw):
        return sa.evaluate_assertion(inst(kind), summ(**kw))["status"]

    def test_distinct_statuses(self):
        self.assertEqual(self.st(), "nonvacuous_pass")
        self.assertEqual(self.st(attemptCount=0, nonvacuousPassCount=0), "attempt0")
        self.assertEqual(self.st(nonvacuousPassCount=0, vacuousCount=5), "vacuous_only")
        self.assertEqual(self.st(nonvacuousPassCount=0, disabledCount=5), "disabled")
        self.assertEqual(self.st(pendingCount=1), "pending")
        self.assertEqual(self.st(failCount=1), "failed")

    def test_no_summary_and_null_stats_not_pass(self):
        self.assertEqual(sa.evaluate_assertion(inst(), None)["status"], "not_run")
        r = sa.evaluate_assertion(inst(), summ(vacuousCount=None))
        self.assertEqual((r["status"], r["reason"]), ("unknown", "statistics_unknown"))
        self.assertFalse(r["autoPass"])

    def test_assume_and_cover_not_assert(self):
        self.assertEqual(self.st("assume"), "constraint_checked")
        self.assertEqual(self.st("assume", failCount=1), "constraint_violated")
        self.assertEqual(self.st("cover"), "covered")
        self.assertEqual(self.st("cover", nonvacuousPassCount=0, pendingCount=0), "not_covered")
        self.assertEqual(sa.evaluate_assertion(inst("bogus"), summ())["reason"], "unsupported_kind")

    def test_mismatch_and_invalid(self):
        r = sa.evaluate_assertion(inst(), summ(), snapshot="s2")
        self.assertEqual(r["reason"], "snapshot_or_profile_mismatch")
        self.assertEqual(sa.evaluate_assertion(inst(), summ(), profile="q")["status"], "unknown")
        self.assertEqual(sa.evaluate_assertion(inst(), summ(ref="other"))["reason"], "instance_mismatch")
        self.assertEqual(sa.evaluate_assertion(inst(), summ(failCount=-1))["reason"], "invalid_count")

    def cp(self, **kw):
        c = dict(id="c", needs=dict(antecedent="a", observation="o", completion="d"))
        c.update(kw)
        return c

    def test_checkpoint(self):
        ok = sa.evaluate_assertion(inst(), summ())
        self.assertEqual(sa.evaluate_checkpoint(self.cp(), [ok])["status"], "supported")
        self.assertFalse(sa.evaluate_checkpoint(self.cp(), [ok])["autoPass"])
        r = sa.evaluate_checkpoint(self.cp(remainingObligations=["timing"]), [ok])
        self.assertEqual((r["status"], r["remainingObligations"]), ("partial", ["timing"]))
        vac = sa.evaluate_assertion(inst(), summ(nonvacuousPassCount=0, vacuousCount=5))
        self.assertEqual(sa.evaluate_checkpoint(self.cp(), [vac])["status"], "vacuous_only")
        unk = sa.evaluate_assertion(inst(), summ(attemptCount=None))
        self.assertEqual(sa.evaluate_checkpoint(self.cp(), [unk])["status"], "unknown")

    def test_checkpoint_boundaries(self):
        a = sa.evaluate_assertion(inst(ref="i1"), summ())
        b = sa.evaluate_assertion(inst(ref="i2"), summ(ref="i2"))
        self.assertEqual(sa.evaluate_checkpoint(self.cp(), [a, b])["reason"], "aggregation_rule_not_approved")
        self.assertEqual(sa.evaluate_checkpoint(self.cp(), [a, b], dict(approved=False))["status"], "unknown")
        self.assertEqual(sa.evaluate_checkpoint(self.cp(), [a, b], dict(approved=True))["status"], "supported")
        assume = sa.evaluate_assertion(inst("assume", "i3"), summ(ref="i3"))
        r = sa.evaluate_checkpoint(self.cp(), [assume])
        self.assertEqual(r["reason"], "no_assert_evidence")
        self.assertEqual(sa.evaluate_checkpoint(dict(id="c"), [a])["reason"], "checkpoint_needs_undefined")
        bad = sa.evaluate_assertion(inst(ref="i2"), summ(ref="i2", failCount=1))
        self.assertEqual(sa.evaluate_checkpoint(self.cp(), [a, bad], dict(approved=True))["status"], "failed")


if __name__ == "__main__":
    unittest.main()
