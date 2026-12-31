import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".."))
import regression_management as rm


def T(seed=1, c="c1"):
    return {"testRef": "t", "profileId": "p", "seed": seed, "compileDigest": c, "runOptionsDigest": "o"}


def mk(**kw):
    return rm.Regression({"id": "P", "revision": 1, "snapshotId": "s", "requiredTargets": [T(1), T(2)]}, **kw)


class Tests(unittest.TestCase):
    def test_frozen_and_queue(self):
        plan = {"id": "P", "revision": 1, "snapshotId": "s", "requiredTargets": [T(1), T(2)]}
        r = rm.Regression(plan)
        plan["requiredTargets"].append(T(3))
        r.plan["snapshotId"] = "changed"
        r.targets.clear()
        self.assertEqual(r.plan['snapshotId'], 's')
        self.assertEqual(len(r.queue()), 2)
        k = r.queue()[0]
        r.start_attempt(k)
        self.assertEqual(len(r.queue()), 1)
        self.assertNotIn(k, r.queue())
        with self.assertRaises(ValueError): r.start_attempt("nope")
        with self.assertRaises(ValueError): rm.Regression({"id": "P"})

    def test_retry_keeps_first_fail(self):
        r = mk(); k = r.queue()[0]
        a = r.start_attempt(k); r.finish_attempt(a["attemptId"], "completed", 1)
        with self.assertRaises(ValueError): r.start_attempt(k)
        b = r.start_attempt(k, retry_of=a["attemptId"]); r.finish_attempt(b["attemptId"], "completed", 0)
        h = r.attempts_of(k)
        self.assertEqual([x["exitCode"] for x in h], [1, 0])
        self.assertEqual(h[1]["retryOf"], h[0]["attemptId"])
        with self.assertRaises(ValueError): r.finish_attempt(b["attemptId"], "completed", 0)

    def test_same_seed_other_revision_distinct(self):
        self.assertNotEqual(rm.target_key(T(1, "c1")), rm.target_key(T(1, "c2")))

    def test_manifest_idempotent_conflict(self):
        r = mk(); m = {"runId": "R1", "snapshotId": "s", "revision": 1, "x": 1}
        self.assertEqual(r.import_manifest(m), "imported")
        self.assertEqual(r.import_manifest(dict(m)), "unchanged")
        with self.assertRaises(rm.Conflict): r.import_manifest({"runId": "R1", "snapshotId": "s", "revision": 1, "x": 2})
        with self.assertRaises(ValueError): r.import_manifest({"x": 1})

    def test_invocation_policy(self):
        pol = {"timeoutSec": 5, "maxOutputBytes": 10, "envAllowlist": ["A"]}
        with self.assertRaises(PermissionError): rm.build_invocation(pol, ["x"], {}, False)
        with self.assertRaises(ValueError): rm.build_invocation(pol, "x y", {}, True)
        with self.assertRaises(ValueError): rm.build_invocation({"envAllowlist": []}, ["x"], {}, True)
        inv = rm.build_invocation(pol, ["x"], {"A": "1", "SECRET": "2"}, True)
        self.assertEqual(inv["env"], {"A": "1"})

    def test_run_limits(self):
        pol = {"timeoutSec": 10, "maxOutputBytes": 4, "envAllowlist": ["SYSTEMROOT"]}
        env = dict(os.environ)
        inv = rm.build_invocation(pol, [sys.executable, "-c", "print('abcdefgh')"], env, True)
        st, code, out, trunc = rm.run_invocation(inv)
        self.assertEqual((st, code, len(out), trunc), ("completed", 0, 4, True))
        inv = rm.build_invocation({**pol, "timeoutSec": 0.5}, [sys.executable, "-c", "import time;time.sleep(5)"], env, True)
        self.assertEqual(rm.run_invocation(inv)[0], "timeout")
        inv = rm.build_invocation(pol, ["/no/such/exe"], {}, True)
        self.assertEqual(rm.run_invocation(inv)[0], "infra_error")

    def test_classify(self):
        c = lambda st, code=0: {"executionStatus": st, "exitCode": code}
        self.assertEqual(rm.classify(c("timeout")), "timeout")
        self.assertEqual(rm.classify(c("infra_error")), "infra_failure")
        self.assertEqual(rm.classify(c("completed", 1), False), "compile_failure")
        self.assertEqual(rm.classify(c("completed", 1), True, ["fail"]), "verification_fail")
        self.assertEqual(rm.classify(c("completed"), True, None), "incomplete")
        self.assertEqual(rm.classify(c("completed"), True, ["pass", "unevaluated"]), "incomplete")
        self.assertEqual(rm.classify(c("completed"), True, ["pass"]), "pass")
        self.assertEqual(rm.classify(c("completed"), None, ["pass"]), "unknown")
        self.assertEqual(rm.classify(c("not_run")), "not_run")

    def test_seed_convention(self):
        self.assertEqual(mk().combine_seeds("any", [2, 1]), "unknown")
        r = mk(approved_seed_conventions=["C"])
        self.assertEqual(r.combine_seeds("C", [2, 1])["seeds"], [1, 2])
        self.assertEqual(r.combine_seeds("D", [1]), "unknown")


if __name__ == "__main__":
    unittest.main()
