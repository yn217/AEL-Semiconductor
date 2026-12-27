import copy
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".."))
import human_review_group as g


def ob(i, **kw):
    base = {"id": i, "kind": "rtl-link", "semantics": "write", "guardEffect": "ge", "exceptions": "-",
            "priority": 1, "timing": "t", "scope": "s", "instance": "u0", "parameters": "D8",
            "clockReset": "clk/rst", "evidenceDigest": "e1", "targetVersion": "v1", "digest": "d" + i,
            "severity": "P3", "equivalence": "proven", "status": "unreviewed", "authors": ["ai"]}
    base.update(kw)
    return base


def population():
    obs = [ob("a%d" % i) for i in range(70)]
    obs += [ob("p%d" % i, parameters="D16", equivalence="unknown") for i in range(10)]
    obs += [ob("c%d" % i, severity="P0") for i in range(3)]
    return obs


class GroupTests(unittest.TestCase):
    def test_candidates_and_exclusions(self):
        r = g.group_candidates(population())
        self.assertEqual(len(r["candidates"]), 1)
        self.assertEqual(len(r["candidates"][0]["ids"]), 70)
        self.assertIn("equivalenceUnknown", r["excluded"]["p0"])
        self.assertIn("critical", r["excluded"]["c0"])

    def test_same_text_different_param_instance_clock_not_grouped(self):
        for field, val in (("parameters", "D16"), ("instance", "u1"), ("clockReset", "clk2")):
            r = g.group_candidates([ob("x"), ob("y", **{field: val})])
            self.assertEqual(r["candidates"], [], field)

    def test_preview_rejects_ineligible_and_mixed(self):
        obs = population()
        with self.assertRaises(g.GroupRejected):
            g.preview(obs, ["a0", "p0"], ["ev"])
        with self.assertRaises(g.GroupRejected):
            g.preview([ob("x"), ob("y", instance="u1")], ["x", "y"], ["ev"])

    def _ready(self):
        obs = [ob("a%d" % i) for i in range(5)]
        return obs, g.preview(obs, [o["id"] for o in obs], ["ev1"])

    def commit(self, obs, pv, store, **kw):
        args = dict(decision="approve", reviewer="alice", role="approver", confirmed_common=True,
                    confirmed_targets=pv["ids"], now="t")
        args.update(kw)
        return g.commit_group(store, obs, pv, **args)

    def test_atomic_commit(self):
        obs, pv = self._ready()
        store = {"decisions": []}
        self.assertEqual(len(self.commit(obs, pv, store)), 5)
        self.assertEqual(len(store["decisions"]), 5)

    def test_target_change_rejects_all(self):
        obs, pv = self._ready()
        obs[2] = dict(obs[2], digest="changed")
        store = {"decisions": []}
        with self.assertRaises(g.GroupConflict):
            self.commit(obs, pv, store)
        self.assertEqual(store["decisions"], [])

    def test_requires_confirmation_authority_human(self):
        obs, pv = self._ready()
        store = {"decisions": []}
        cases = [dict(confirmed_common=False), dict(confirmed_targets=pv["ids"][:-1]),
                 dict(role="viewer"), dict(reviewer_kind="ai"), dict(reviewer="ai")]
        for kw in cases:
            with self.assertRaises(g.GroupRejected, msg=str(kw)):
                self.commit(obs, pv, store, **kw)
        self.assertEqual(store["decisions"], [])
        self.commit(obs, pv, store, reviewer="ai", allow_self_approval=True)

    def test_second_commit_after_status_change_rejected(self):
        obs, pv = self._ready()
        obs = [dict(o, status="approved") for o in obs]
        with self.assertRaises(g.GroupConflict):
            self.commit(obs, pv, {"decisions": []})

    def test_sample_reproducible_and_non_approving(self):
        ids = ["a%d" % i for i in range(50)]
        s1, s2 = g.audit_sample(ids, 5, 42), g.audit_sample(ids, 5, 42)
        self.assertEqual(s1["sample"], s2["sample"])
        self.assertNotEqual(s1["sample"], g.audit_sample(ids, 5, 43)["sample"])
        self.assertEqual(len(s1["unsampled"]), 45)
        self.assertEqual(s1["approvedByAudit"], [])

    def test_counts(self):
        c = g.counts(range(10), [0, 1], [2], [0, 1, 3, 4])
        self.assertEqual((c["E"], c["V"], c["A"], c["X"], c["remaining"]), (10, 4, 2, 1, 7))
        self.assertIsNone(g.counts([], [], [], [])["approvalRate"])


if __name__ == "__main__":
    unittest.main()
