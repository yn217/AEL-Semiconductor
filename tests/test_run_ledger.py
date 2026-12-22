"""Run ledger: states, lease, idempotent commit, fault injection, recovery (SEC-011)."""
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from run_ledger import RunLedger, LedgerError, TASK_TRANSITIONS


def keys(n, p="OBL"):
    return [f"{p}-{i:04d}" for i in range(n)]


class LedgerCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "ledger.db"
        self.led = RunLedger(self.path)
        self.addCleanup(self.tmp.cleanup)
        self.addCleanup(lambda: self.led.close())

    def fresh(self):
        self.led.close()
        self.path = Path(tempfile.mkdtemp(dir=self.tmp.name)) / "ledger.db"
        self.led = RunLedger(self.path)

    def plan(self, n=10, tasks=1):
        self.expected = {f"T{i}": set(keys(n, f"T{i}")) for i in range(tasks)}
        self.led.create_plan("P", "pd", {t: {"scope_digest": "s1", "obligations": sorted(k)}
                                         for t, k in self.expected.items()})

    def run_attempt(self, now=0, ttl=10, worker="w"):
        tid, att, gen = self.led.lease(worker, now, ttl)
        self.led.start(att, gen)
        return tid, att, gen

    def commit_all(self, tid, att, gen, ks):
        self.led.stage_result(att, {k: f"result-{k}" for k in ks})
        return self.led.commit_result(att, gen)


class StateTests(LedgerCase):
    def test_full_cycle_complete(self):
        self.plan(5)
        tid, att, gen = self.run_attempt()
        r = self.commit_all(tid, att, gen, keys(5, "T0"))
        self.assertEqual(len(r["committed"]), 5)
        self.assertEqual(self.led.db.execute("SELECT state FROM tasks").fetchone()[0], "COMPLETE")

    def test_staging_alone_is_not_done(self):
        self.plan(3)
        tid, att, gen = self.run_attempt()
        self.led.stage_result(att, {"T0-0000": "x"})
        self.assertEqual(len(self.led.remaining(tid)), 3)

    def test_illegal_transition_rejected(self):
        self.plan(2)
        with self.assertRaises(LedgerError):
            self.led.requeue("T0")  # READY -> READY
        self.assertNotIn("READY", TASK_TRANSITIONS["COMPLETE"])

    def test_foreign_obligation_rejected_and_partial(self):
        self.plan(3)
        tid, att, gen = self.run_attempt()
        self.led.stage_result(att, {"T0-0000": "a", "OTHER": "b"})
        r = self.led.commit_result(att, gen)
        self.assertEqual((r["committed"], r["rejected"]), (["T0-0000"], ["OTHER"]))
        self.assertEqual(self.led.db.execute("SELECT state FROM tasks").fetchone()[0], "PARTIAL")

    def test_retry_limit_then_failed(self):
        self.plan(2)
        for i in range(3):
            tid, att, gen = self.run_attempt()
            self.led.mark_retry_wait(att, gen, "RATE_LIMIT", max_retries=2)
            st = self.led.db.execute("SELECT state FROM tasks").fetchone()[0]
            if st == "RETRY_WAIT":
                self.led.requeue(tid)
        self.assertEqual(st, "FAILED")

    def test_pause_waits_for_checkpoint(self):
        self.plan(4)
        tid, att, gen = self.run_attempt()
        self.led.request_pause(tid)
        self.assertEqual(self.led.db.execute("SELECT state FROM tasks").fetchone()[0], "PAUSE_REQUESTED")
        self.assertIsNone(self.led.lease("w2", 1, 10))
        self.commit_all(tid, att, gen, keys(2, "T0"))
        self.assertEqual(self.led.db.execute("SELECT state FROM tasks").fetchone()[0], "PAUSED")

    def test_scope_change_marks_stale(self):
        self.plan(2)
        self.assertTrue(self.led.mark_stale("T0", "s2"))
        self.assertEqual(self.led.db.execute("SELECT state FROM tasks").fetchone()[0], "STALE")
        self.assertIsNone(self.led.lease("w", 0, 5))


class LeaseTests(LedgerCase):
    def test_two_workers_do_not_share_task(self):
        self.plan(2)
        a = RunLedger(self.path)
        self.addCleanup(a.close)
        self.assertIsNotNone(self.led.lease("w1", 0, 5))
        self.assertIsNone(a.lease("w2", 0, 5))

    def test_late_old_worker_rejected_without_double_commit(self):
        self.plan(4)
        tid, att1, g1 = self.run_attempt(now=0, ttl=5)
        self.assertEqual(self.led.expire_leases(100), ["T0"])
        tid, att2, g2 = self.run_attempt(now=100, worker="w2")
        self.assertEqual(g2, g1 + 1)
        self.led.stage_result(att1, {"T0-0000": "late"})
        with self.assertRaises(LedgerError):
            self.led.commit_result(att1, g1)
        self.assertEqual(len(self.led.remaining(tid)), 4)
        self.assertEqual(self.led.db.execute("SELECT COUNT(*) FROM events WHERE kind='STALE_RESULT_REJECTED'").fetchone()[0], 1)
        self.commit_all(tid, att2, g2, keys(4, "T0"))
        self.assertEqual(self.led.db.execute("SELECT COUNT(*) FROM results").fetchone()[0], 4)

    def test_heartbeat_extends_lease(self):
        self.plan(2)
        tid, att, gen = self.run_attempt(ttl=5)
        self.led.heartbeat(att, gen, 4, 5)
        self.assertEqual(self.led.expire_leases(6), [])
        self.assertEqual(self.led.expire_leases(10), ["T0"])


class IdempotencyTests(LedgerCase):
    def test_resend_same_digest_is_idempotent_and_different_is_conflict(self):
        self.plan(2)
        tid, att, gen = self.run_attempt()
        self.commit_all(tid, att, gen, ["T0-0000"])
        self.led.requeue(tid)
        tid, att2, gen2 = self.run_attempt(worker="w2")
        self.led.stage_result(att2, {"T0-0000": "result-T0-0000", "T0-0001": "z"})
        r = self.led.commit_result(att2, gen2)
        self.assertEqual((r["duplicate"], r["committed"]), (["T0-0000"], ["T0-0001"]))
        self.led.requeue(tid) if self.led.remaining(tid) else None

    def test_conflicting_content_kept_not_overwritten(self):
        self.plan(3)
        tid, att, gen = self.run_attempt()
        self.commit_all(tid, att, gen, ["T0-0000"])
        self.led.requeue(tid)
        tid, att2, gen2 = self.run_attempt()
        self.led.stage_result(att2, {"T0-0000": "DIFFERENT"})
        r = self.led.commit_result(att2, gen2)
        self.assertEqual(r["conflict"], ["T0-0000"])
        self.assertEqual(self.led.db.execute("SELECT payload FROM results WHERE key='T0-0000'").fetchone()[0], "result-T0-0000")
        self.assertEqual(self.led.db.execute("SELECT COUNT(*) FROM conflicts").fetchone()[0], 1)


class FaultInjectionTests(LedgerCase):
    def crash_at(self, point):
        def hook(p):
            if p == point:
                raise RuntimeError("crash")
        self.led.fault = hook

    def test_crash_in_commit_rolls_back_everything(self):
        for point in ("before_commit", "after_results", "before_tx_end"):
            with self.subTest(point=point):
                self.fresh()
                self.plan(6)
                tid, att, gen = self.run_attempt()
                self.commit_all(tid, att, gen, keys(2, "T0"))
                self.led.requeue(tid)
                tid, att, gen = self.run_attempt()
                self.led.stage_result(att, {k: f"result-{k}" for k in keys(6, "T0")[2:5]})
                self.crash_at(point)
                with self.assertRaises(RuntimeError):
                    self.led.commit_result(att, gen)
                self.led.close()
                led2 = RunLedger(self.path)
                self.led = led2
                self.assertEqual(led2.db.execute("SELECT COUNT(*) FROM results").fetchone()[0], 2)
                rep = led2.recover(1000, self.expected, force=True)
                self.assertEqual(rep["problems"], [])
                self.assertEqual(rep["tasks"]["T0"]["staged"], 3)
                self.assertEqual(len(rep["tasks"]["T0"]["remaining"]), 4)
                tid, att, gen = led2.lease("w", 1001, 5)
                led2.start(att, gen)
                led2.stage_result(att, {k: f"result-{k}" for k in rep["tasks"]["T0"]["remaining"]})
                led2.commit_result(att, gen)
                self.assertEqual(led2.remaining("T0"), [])

    def test_restart_with_live_lease_requeues_only_remaining(self):
        self.plan(100)
        tid, att, gen = self.run_attempt()
        self.commit_all(tid, att, gen, keys(40, "T0"))
        self.led.requeue(tid)
        tid, att, gen = self.run_attempt()
        self.led.stage_result(att, {k: f"result-{k}" for k in keys(100, "T0")[40:55]})
        self.led.close()
        self.led = RunLedger(self.path)  # PC restart
        rep = self.led.recover(0, self.expected, force=True)
        t = rep["tasks"]["T0"]
        self.assertEqual((len(t["committed"]), len(t["remaining"]), t["staged"]), (40, 60, 15))
        self.assertEqual(t["state"], "READY")
        self.assertEqual(set(t["committed"]) | set(t["remaining"]), self.expected["T0"])

    def test_recover_detects_expected_set_mismatch(self):
        self.plan(3)
        bad = {"T0": self.expected["T0"] | {"EXTRA"}}
        self.assertTrue(self.led.recover(0, bad)["problems"])

    def test_checkpoints_monotonic(self):
        self.plan(6)
        for lo in range(0, 6, 2):
            tid, att, gen = self.run_attempt()
            self.commit_all(tid, att, gen, keys(6, "T0")[lo:lo + 2])
            if self.led.remaining(tid):
                self.led.requeue(tid)
        seqs = [r[0] for r in self.led.db.execute("SELECT sequence FROM checkpoints ORDER BY sequence")]
        self.assertEqual(seqs, list(range(1, len(seqs) + 1)))


class HandoffTests(LedgerCase):
    def test_independent_package_excludes_prior_results_and_secrets(self):
        self.plan(3)
        tid, att, gen = self.run_attempt()
        self.commit_all(tid, att, gen, ["T0-0000"])
        cont = self.led.handoff_package(tid, "src1", "VP1", "C1")
        ind = self.led.handoff_package(tid, "src1", "VP1", "C1", independent=True)
        self.assertEqual(cont["remainingObligations"], ["T0-0001", "T0-0002"])
        self.assertIn("acceptedResultDigests", cont)
        self.assertNotIn("acceptedResultDigests", ind)
        self.assertNotIn("result-T0-0000", str(ind))


class ScaleMeasure(LedgerCase):
    def test_scaled_fixtures_resume_set_equality(self):
        for pages in (500, 1000, 2000):
            with self.subTest(pages=pages):
                self.fresh()
                tasks, per = pages // 10, 20
                exp = {f"T{i:03d}": set(keys(per, f"T{i:03d}")) for i in range(tasks)}
                t0 = time.perf_counter()
                self.led.create_plan("P", "pd", {t: {"scope_digest": "s", "obligations": sorted(k)} for t, k in exp.items()})
                t_plan = time.perf_counter() - t0
                done = 0
                for _ in range(tasks // 2):
                    tid, att, gen = self.run_attempt()
                    ks = sorted(exp[tid])[:per // 2]
                    self.commit_all(tid, att, gen, ks)
                    done += len(ks)
                self.led.close()
                self.led = RunLedger(self.path)
                t1 = time.perf_counter()
                rep = self.led.recover(0, exp, force=True)
                t_rec = time.perf_counter() - t1
                self.assertEqual(rep["problems"], [])
                union = {k for t in rep["tasks"].values() for k in t["committed"] + t["remaining"]}
                self.assertEqual(union, set().union(*exp.values()))
                resub = sum(len(t["remaining"]) for t in rep["tasks"].values())
                print(f"pages={pages} plan={t_plan:.3f}s recover={t_rec:.3f}s db={self.path.stat().st_size}B resubmit={resub}")
                self.assertEqual(resub, tasks * per - done)


if __name__ == "__main__":
    unittest.main()
