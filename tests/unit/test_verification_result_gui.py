import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".."))
from verification_result_gui import cluster_failures, derive_test_result, failure_signature, obligation_rates


def ids(prefix, n):
    return {"%s%d" % (prefix, i) for i in range(n)}


class RatesTest(unittest.TestCase):  # VR-T40
    def test_issue_example(self):
        E = ids("o", 1000)
        r = obligation_rates(E, ids("o", 450), ids("o", 380), ids("o", 300),
                             {"o%d" % i for i in range(900, 950)})
        self.assertEqual((r["executionRate"], r["passRate"], r["approvalRate"]), (0.45, 0.38, 0.3))
        self.assertEqual(r["remainingCount"], 650)
        self.assertFalse(r["provisional"])

    def test_zero_denominator_has_no_rate(self):
        r = obligation_rates(set(), set(), set(), set(), set())
        self.assertIsNone(r["passRate"])
        self.assertTrue(r["provisional"])

    def test_outside_ids_do_not_grow_denominator(self):
        r = obligation_rates({"a"}, {"a", "z"}, set(), set(), set())
        self.assertEqual((r["denominator"], r["executionRate"]), (1, 1.0))
        self.assertEqual(r["outsideExpected"], {"executed": ["z"]})


class ResultTest(unittest.TestCase):
    base = dict(execState="COMPLETED", evidence="CURRENT", comparedCount=10, checkersEvaluated=True,
                exitCode=0, uvmErrors=0)

    def res(self, **kw):
        return derive_test_result(dict(self.base, **kw))

    def test_pass(self):
        self.assertEqual(self.res()["result"], "PASS")

    def test_exit0_not_enough(self):  # T23/T30/T31/T22/T32
        self.assertEqual(self.res(comparedCount=0)["result"], "UNKNOWN")
        self.assertEqual(self.res(uncomparedAtEnd=2)["result"], "UNKNOWN")
        self.assertEqual(self.res(evidence="SYNTHETIC")["result"], "UNKNOWN")
        self.assertEqual(self.res(timedOut=True)["result"], "FAIL")
        self.assertEqual(self.res(execState="RUNNING")["result"], "NOT_EVALUATED")

    def test_failure(self):
        self.assertEqual(self.res(failures=["f1"])["result"], "FAIL")
        self.assertEqual(self.res(evidence="STALE", failures=["f1"])["result"], "UNKNOWN")
        self.assertEqual(self.res(comparedCount=-1)["result"], "UNKNOWN")
        for flags in (dict(checkersEvaluated="false"), dict(disabledChecks=0),
                      dict(timedOut="false"), dict(failures=None)):
            with self.subTest(flags=flags):
                self.assertEqual(self.res(**flags)["result"], "UNKNOWN")


class ClusterTest(unittest.TestCase):  # T34
    def fail(self, sid, diff="-1", msg="mismatch"):
        return dict(stableId=sid, checkerId="c", instance="u", condition="wr", timeRelation="post",
                    valueDiff=diff, dependencyCandidates=[], revision="r1", message=msg)

    def test_same_message_different_cause_not_merged(self):
        cl = cluster_failures([self.fail("a"), self.fail("b", diff="+2")])
        self.assertEqual(len(cl), 2)

    def test_merged_keeps_all_members_unconfirmed(self):
        cl = cluster_failures([self.fail("a"), self.fail("b", msg="other text")])
        self.assertEqual(len(cl), 1)
        self.assertEqual(cl[0]["memberIds"], ["a", "b"])
        self.assertFalse(cl[0]["causeConfirmed"])

    def test_missing_field(self):
        with self.assertRaises(ValueError):
            failure_signature({"checkerId": "c"})


if __name__ == "__main__":
    unittest.main()
