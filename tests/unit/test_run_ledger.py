"""Run ledger: states, lease, idempotent commit, fault injection, recovery (SEC-011)."""
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from run_ledger import RunLedger, LedgerError, TASK_TRANSITIONS, digest_of
from sael.verification.run_ledger import _file_digest


class StreamingArtifactHashTests(unittest.TestCase):
    def test_large_artifact_hash_is_streamed(self):
        from hashlib import sha256
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'artifact'
            data = b'x' * (3 * 1024 * 1024 + 17)
            path.write_bytes(data)
            with patch.object(Path, 'read_bytes', side_effect=AssertionError('whole-file read')):
                self.assertEqual(_file_digest(path), sha256(data).hexdigest())


def keys(n, p="OBL"):
    return [f"{p}-{i:04d}" for i in range(n)]


class LedgerCase(unittest.TestCase):
    def test_manual_resume_cannot_replace_live_attempt(self):
        self.plan(n=2)
        tid, att, gen = self.run_attempt()
        self.led.request_pause(tid)
        with self.assertRaises(LedgerError):
            self.led.requeue(tid, reason="MANUAL_RESUME")
        self.assertEqual(self.led.db.execute("SELECT state FROM tasks WHERE task_id=?", (tid,)).fetchone()[0],
                         "PAUSE_REQUESTED")
        ks = sorted(self.expected[tid])
        self.led.stage_result(att, {ks[0]: "value"})
        self.led.commit_result(att, gen, 1)
        self.assertEqual(self.led.db.execute("SELECT state FROM tasks WHERE task_id=?", (tid,)).fetchone()[0], "PAUSED")
        self.led.requeue(tid, reason="MANUAL_RESUME")
        self.assertEqual(self.led.remaining(tid), ks[1:])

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
    def test_plan_rejects_dependency_cycles_before_writing(self):
        tasks = {name: dict(scope_digest='s', obligations=[name], depends_on=deps)
                 for name, deps in {'A': ['B'], 'B': ['C'], 'C': ['A'], 'D': ['A']}.items()}
        with self.assertRaisesRegex(LedgerError, 'dependency cycle'):
            self.led.create_plan('P', 'digest', tasks)
        self.assertEqual(self.led.db.execute('SELECT COUNT(*) FROM plans').fetchone()[0], 0)
        tasks['C']['depends_on'] = []
        self.led.create_plan('P', 'digest', tasks)
        self.assertEqual(self.led.db.execute('SELECT COUNT(*) FROM tasks').fetchone()[0], 4)

    def test_plan_completion_keeps_approval_separate_from_processing(self):
        self.plan(2)
        preview = self.led.plan_completion_preview("P", limit=1)
        self.assertEqual((preview['expected'], preview['remaining'], len(preview['missing'])), (2, 2, 1))
        self.assertEqual(preview['nextOffset'], 1)
        tid, att, gen = self.run_attempt()
        self.commit_all(tid, att, gen, self.expected[tid])
        preview = self.led.plan_completion_preview("P")
        self.assertTrue(preview['readyForReview'])
        self.assertIsNone(preview['approved'])
        self.assertFalse(preview['canClose'])

    def test_resource_wait_preserves_requested_pause(self):
        self.plan(2)
        tid, att, gen = self.run_attempt()
        self.led.request_pause(tid)
        self.led.mark_resource_wait(att, gen, "RATE_LIMIT", 1)
        row = self.led.db.execute("SELECT state,reason,retries FROM tasks WHERE task_id=?", (tid,)).fetchone()
        self.assertEqual(tuple(row), ("PAUSED", "RATE_LIMIT", 0))

    def test_resource_wait_preserves_retry_budget_and_fences_expired_lease(self):
        self.plan(2)
        tid, att, gen = self.run_attempt()
        with self.assertRaises(LedgerError):
            self.led.mark_resource_wait(att, gen, "QUOTA_EXHAUSTED", 10)
        self.led.mark_resource_wait(att, gen, "QUOTA_EXHAUSTED", 1)
        row = self.led.db.execute("SELECT state,retries,retry_not_before FROM tasks WHERE task_id=?", (tid,)).fetchone()
        self.assertEqual(tuple(row), ("RETRY_WAIT", 0, None))

    def test_commit_checkpoint_counts_without_materializing_remaining_keys(self):
        self.plan(n=1000)
        tid, att, gen = self.run_attempt()
        key = min(self.expected[tid])
        self.led.stage_result(att, {key: 'value'})
        with patch.object(self.led, 'remaining', side_effect=AssertionError('unbounded key list')):
            self.led.commit_result(att, gen, 1)
        cp = self.led.db.execute('SELECT remaining_count FROM checkpoints WHERE task_id=? ORDER BY sequence DESC LIMIT 1',
                                 (tid,)).fetchone()
        self.assertEqual(cp[0], 999)

    def test_recovery_preview_is_readonly(self):
        self.plan(n=2)
        tid, att, gen = self.run_attempt()
        ks = sorted(self.expected[tid])
        self.led.stage_result(att, {ks[0]: "value"})
        self.led.commit_result(att, gen, 1)
        before = list(self.led.db.iterdump())
        preview = self.led.preview_recovery(tid, self.expected[tid], now=20, plan_digest="wrong")
        self.assertEqual(preview["recoveryPreview"]["validCommittedCount"], 1)
        self.assertEqual(preview["recoveryPreview"]["remainingCount"], 1)
        self.assertIn("PLAN_DIGEST_CHANGED", preview["recoveryPreview"]["blockers"])
        self.assertEqual(before, list(self.led.db.iterdump()))

    def test_cancel_impact_includes_transitive_dependencies(self):
        self.led.create_plan("P", "pd", {
            "A": dict(scope_digest="s", obligations=["a"]),
            "B": dict(scope_digest="s", obligations=["b"], depends_on=["A"]),
            "C": dict(scope_digest="s", obligations=["c"], depends_on=["B"])})
        impact = self.led.cancel_impact("A")
        self.assertEqual(impact["total"], 2)
        first = self.led.cancel_impact("A", limit=1)
        second = self.led.cancel_impact("A", offset=first["nextOffset"], limit=1)
        self.assertEqual(first["dependents"] + second["dependents"], impact["dependents"])
        self.assertIsNone(second["nextOffset"])
        self.assertEqual([r["task_id"] for r in impact["dependents"]], ["B", "C"])
        self.assertEqual(first["impactDigest"], second["impactDigest"])
        self.led.request_cancel("B")
        with self.assertRaisesRegex(LedgerError, "dependency impact changed"):
            self.led.request_cancel("A", impact_digest=impact["impactDigest"])

    def test_priority_preview_dispatch_and_stale_change(self):
        self.plan(n=1, tasks=3)
        preview = self.led.priority_preview("T2", -10)
        self.assertEqual((preview["oldPosition"], preview["newPosition"]), (3, 1))
        self.led.set_priority("T2", -10, preview["digest"], "operator", "urgent")
        self.assertEqual(self.led.lease("worker", 1, 10)[0], "T2")
        with self.assertRaisesRegex(LedgerError, "queue changed"):
            self.led.set_priority("T1", -20, preview["digest"], "operator", "stale")
        with self.assertRaisesRegex(LedgerError, "only ready"):
            self.led.priority_preview("T2", 0)

    def test_cancel_fences_live_attempt_until_explicit_stop_confirmation(self):
        self.plan(2)
        tid, att, gen = self.run_attempt()
        self.led.request_cancel(tid, 1)
        self.assertEqual(self.led.db.execute("SELECT state FROM tasks").fetchone()[0], "CANCEL_REQUESTED")
        with self.assertRaisesRegex(LedgerError, "stop confirmation required"):
            self.led.request_cancel(tid, 2)
        with self.assertRaisesRegex(LedgerError, "stale lease"):
            self.led.heartbeat(att, gen, 2, 10)
        with self.assertRaisesRegex(LedgerError, "stale lease"):
            self.led.commit_result(att, gen, 2)
        with self.assertRaises(LedgerError):
            self.led.confirm_cancel(tid, att, gen + 1, 2)
        self.led.confirm_cancel(tid, att, gen, 3)
        self.assertEqual(self.led.db.execute("SELECT state FROM tasks").fetchone()[0], "CANCELLED")
        self.assertEqual(self.led.db.execute("SELECT state FROM attempts").fetchone()[0], "INTERRUPTED")
        self.assertEqual(len(self.led.remaining(tid)), 2)

    def test_cancel_waiting_task_needs_no_external_confirmation(self):
        self.plan(2)
        self.led.request_cancel("T0", 1)
        self.assertEqual(self.led.db.execute("SELECT state FROM tasks").fetchone()[0], "CANCELLED")
        self.assertIsNone(self.led.lease("w", 2, 10))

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
    def test_queue_totals_follow_commits_without_recounting(self):
        self.plan(3)
        self.assertEqual(self.led.queue_totals(), (3, 0))
        tid, att, gen = self.run_attempt()
        self.commit_all(tid, att, gen, ['T0-0000', 'T0-0001'])
        self.assertEqual(self.led.queue_totals(), (3, 2))
        self.led.db.execute("DELETE FROM results WHERE task_id=? AND key=?", (tid, 'T0-0000'))
        self.assertEqual(self.led.queue_totals(), (3, 1))
        self.led.db.execute("UPDATE obligations SET key=? WHERE task_id=? AND key=?", ('other', tid, 'T0-0001'))
        self.assertEqual(self.led.queue_totals(), (3, 0))

    def test_deadline_is_expired_and_invalid_times_cannot_commit(self):
        self.plan(2)
        tid, att, gen = self.run_attempt(ttl=5)
        self.led.stage_result(att, {'T0-0000': 'value'})
        for now in (float('nan'), float('inf'), None, 5):
            with self.assertRaises(LedgerError):
                self.led.commit_result(att, gen, now)
        with self.assertRaises(LedgerError):
            self.led.expire_leases(float('nan'))
        self.assertEqual(self.led.expire_leases(5), [tid])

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
        observed = self.led.db.execute('SELECT created_at,heartbeat_at,ended_at FROM attempts WHERE attempt_id=?',
                                       (att,)).fetchone()
        self.assertEqual(tuple(observed), (0, 4, None))
        self.assertEqual(self.led.expire_leases(6), [])
        self.assertEqual(self.led.expire_leases(10), ["T0"])
        self.assertEqual(self.led.db.execute('SELECT ended_at FROM attempts WHERE attempt_id=?', (att,)).fetchone()[0], 10)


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


class ArtifactCase(LedgerCase):
    def setUp(self):
        super().setUp()
        self.led.close()
        self.art = Path(self.tmp.name) / "art"
        self.led = RunLedger(self.path, artifact_dir=self.art)

    def plan_inputs(self, n=4, **extra):
        self.expected = {"T0": set(keys(n, "T0"))}
        spec = {"scope_digest": "s1", "obligations": sorted(self.expected["T0"]),
                "input_manifest": {"pages": [1, 2]}, "source_version": "src1", "viewpoint_version": "vp1",
                "contract_version": "c1"}
        spec.update(extra)
        self.led.create_plan("P", "pd", {"T0": spec},
                             context={"project": "proj", "snapshot": "snap", "profile": "prof",
                                      "budget_policy": {"tokens": 1000}})
        self.mdig = self.led.db.execute("SELECT input_digest FROM task_inputs").fetchone()[0]

    def commit_some(self, ks, **kw):
        tid, att, gen = self.run_attempt()
        self.led.stage_result(att, {k: f"result-{k}" for k in ks})
        return tid, att, gen, self.led.commit_result(att, gen, **kw)


class PersistenceTests(ArtifactCase):
    def test_context_inputs_deps_policy_and_checkpoint_fields_persist(self):
        self.plan_inputs(3, policy={"max_retries": 2, "wait_seconds": 60, "shrink_policy": {"pages": 5},
                                    "manual_intervention": {"after": 2}, "manual_deadline_policy": {"hours": 12}})
        self.commit_some(["T0-0000"])
        self.led.close()
        self.led = RunLedger(self.path, artifact_dir=self.art)
        ctx = self.led.db.execute("SELECT * FROM plan_context").fetchone()
        self.assertEqual((ctx["project"], ctx["snapshot"], ctx["profile"]), ("proj", "snap", "prof"))
        self.assertEqual(self.led.get_task_policy("T0")["shrink_policy"], {"pages": 5})
        self.assertEqual(self.led.get_task_policy("T0")["manual_deadline_policy"], {"hours": 12})
        cp = self.led.db.execute("SELECT * FROM checkpoints ORDER BY sequence DESC").fetchone()
        self.assertEqual(cp["input_digest"], self.mdig)
        self.assertEqual(len(json.loads(cp["result_artifact_refs"])), 1)
        ti = self.led.db.execute("SELECT * FROM task_inputs").fetchone()
        self.assertEqual((ti["source_version"], ti["viewpoint_version"], ti["contract_version"]), ("src1", "vp1", "c1"))

    def test_dependency_blocks_lease_until_complete(self):
        self.led.create_plan("P", "pd", {"A": {"scope_digest": "s", "obligations": ["a1"]},
                                         "B": {"scope_digest": "s", "obligations": ["b1"], "depends_on": ["A"]}})
        tid, att, gen = self.run_attempt()
        self.assertEqual(tid, "A")
        self.assertIsNone(self.led.lease("w2", 0, 5))
        self.led.stage_result(att, {"a1": "x"})
        self.led.commit_result(att, gen)
        self.assertEqual(self.led.lease("w2", 1, 5)[0], "B")

    def test_retry_policy_wait_limit_and_unknown_release(self):
        self.plan_inputs(2, policy={"max_retries": 1, "wait_seconds": 30})
        tid, att, gen = self.run_attempt()
        self.led.mark_retry_wait(att, gen, "RATE_LIMIT", now=100)
        r = self.led.db.execute("SELECT state, retry_not_before FROM tasks").fetchone()
        self.assertEqual((r[0], r[1]), ("RETRY_WAIT", 130))
        self.led.requeue(tid)
        tid, att, gen = self.run_attempt()
        self.led.mark_retry_wait(att, gen, "RATE_LIMIT", now=200)
        self.assertEqual(self.led.db.execute("SELECT state FROM tasks").fetchone()[0], "FAILED")
        self.assertEqual(self.led.db.execute("SELECT COUNT(*) FROM errors").fetchone()[0], 2)

    def test_no_wait_policy_leaves_release_time_unknown(self):
        self.plan(2)
        tid, att, gen = self.run_attempt()
        self.led.mark_retry_wait(att, gen, "RATE_LIMIT", now=100)
        self.assertIsNone(self.led.db.execute("SELECT retry_not_before FROM tasks").fetchone()[0])

    def test_block_task_and_unblock(self):
        self.plan(2)
        self.led.block_task("T0", "REQUIRED_REF_MISSING")
        self.assertEqual(self.led.db.execute("SELECT state FROM tasks").fetchone()[0], "BLOCKED")
        self.assertIsNone(self.led.lease("w", 0, 5))
        with self.assertRaises(LedgerError):
            self.led.block_task("T0", "AGAIN")
        self.led.unblock("T0")
        self.assertIsNotNone(self.led.lease("w", 0, 5))

    def test_plan_pause_stops_new_leases(self):
        self.plan(2)
        self.led.request_plan_pause("P")
        self.assertIsNone(self.led.lease("w", 0, 5))
        self.led.resume_plan("P")
        self.assertIsNotNone(self.led.lease("w", 0, 5))


class CommitValidationTests(ArtifactCase):
    def test_manifest_and_version_mismatch_rejected_without_change(self):
        self.plan_inputs(2)
        tid, att, gen = self.run_attempt()
        self.led.stage_result(att, {"T0-0000": "x"})
        for kw in ({"manifest_digest": "bad"}, {"versions": {"source_version": "src2"}},
                   {"versions": {"viewpoint_version": "vp2"}}, {"versions": {"contract_version": "c2"}}):
            with self.assertRaises(LedgerError):
                self.led.commit_result(att, gen, **kw)
        self.assertEqual(self.led.db.execute("SELECT COUNT(*) FROM results").fetchone()[0], 0)
        self.assertEqual(self.led.db.execute("SELECT COUNT(*) FROM events WHERE kind='INPUT_MISMATCH_REJECTED'").fetchone()[0], 4)
        r = self.led.commit_result(att, gen, manifest_digest=self.mdig,
                                   versions={"source_version": "src1", "viewpoint_version": "vp1", "contract_version": "c1"})
        self.assertEqual(r["committed"], ["T0-0000"])

    def test_schema_and_evidence_rejection(self):
        self.plan_inputs(4)
        tid, att, gen = self.run_attempt()
        self.led.stage_result(att, {
            "T0-0000": json.dumps({"verdict": "ok", "evidence": ["p1"]}),
            "T0-0001": json.dumps({"evidence": ["p1"]}),
            "T0-0002": json.dumps({"verdict": "ok", "evidence": []}),
            "T0-0003": "not json"})
        r = self.led.commit_result(att, gen, schema={"required": ["verdict"]}, require_evidence=True,
                                   evidence_check=lambda k, ev: ev == ["p1"])
        self.assertEqual(r["committed"], ["T0-0000"])
        self.assertEqual(sorted(r["rejected"]), ["T0-0001", "T0-0002", "T0-0003"])
        self.assertTrue(r["reasons"]["T0-0001"].startswith("schema"))
        self.assertTrue(r["reasons"]["T0-0002"].startswith("evidence"))
        self.assertEqual(len(self.led.remaining("T0")), 3)

    def test_evidence_check_callback_failure_rejects(self):
        self.plan_inputs(1)
        tid, att, gen = self.run_attempt()
        self.led.stage_result(att, {"T0-0000": json.dumps({"evidence": ["ghost"]})})
        r = self.led.commit_result(att, gen, require_evidence=True, evidence_check=lambda k, ev: False)
        self.assertEqual(r["rejected"], ["T0-0000"])

    def test_orphan_artifact_collected_referenced_kept(self):
        self.plan_inputs(2)
        self.commit_some(["T0-0000"])
        orphan = self.led.put_artifact("never referenced")
        (self.art / "x.tmp").write_text("partial")
        gone = self.led.gc_orphan_artifacts(now=time.time() + 10)
        self.assertEqual(sorted(gone), sorted([orphan.split(":")[1] + ".json", "x.tmp"]))
        self.assertEqual(self.led.verify_artifacts("T0"), [])
        self.assertEqual(self.led.gc_orphan_artifacts(now=time.time() + 10), [])

    def test_gc_respects_grace(self):
        self.plan_inputs(1)
        self.led.put_artifact("fresh")
        self.assertEqual(self.led.gc_orphan_artifacts(now=time.time(), grace=3600), [])


class ExtraFaultTests(ArtifactCase):
    def crash_at(self, point, exc=RuntimeError("crash")):
        def hook(p):
            if p == point:
                raise exc
        self.led.fault = hook

    def reopen(self):
        self.led.close()
        self.led = RunLedger(self.path, artifact_dir=self.art)

    def assert_sets(self, expected_done):
        rep = self.led.recover(1000, self.expected, force=True)
        t = rep["tasks"]["T0"]
        self.assertEqual(set(t["committed"]), expected_done)
        self.assertEqual(set(t["committed"]) | set(t["remaining"]), self.expected["T0"])
        self.assertFalse(set(t["committed"]) & set(t["remaining"]))
        self.assertEqual(self.led.db.execute("SELECT COUNT(*) FROM results").fetchone()[0], len(expected_done))
        return rep

    def test_crash_before_lease_commit_leaves_task_ready(self):
        self.plan_inputs(3)
        self.crash_at("lease_before_commit")
        with self.assertRaises(RuntimeError):
            self.led.lease("w", 0, 5)
        self.reopen()
        self.assertEqual(self.led.db.execute("SELECT state FROM tasks").fetchone()[0], "READY")
        self.assertEqual(self.led.db.execute("SELECT COUNT(*) FROM attempts").fetchone()[0], 0)
        self.assert_sets(set())

    def test_crash_after_lease_commit_recovers_via_expiry(self):
        self.plan_inputs(3)
        self.crash_at("lease_after_commit")
        with self.assertRaises(RuntimeError):
            self.led.lease("w", 0, 5)
        self.reopen()
        self.assertEqual(self.led.db.execute("SELECT state FROM tasks").fetchone()[0], "LEASED")
        self.assertIsNone(self.led.lease("w2", 1, 5))
        rep = self.assert_sets(set())
        self.assertEqual(rep["problems"], [])
        self.assertIsNotNone(self.led.lease("w2", 1001, 5))

    def test_crash_right_after_staging_keeps_staging_not_done(self):
        self.plan_inputs(3)
        tid, att, gen = self.run_attempt()
        self.crash_at("after_stage")
        with self.assertRaises(RuntimeError):
            self.led.stage_result(att, {"T0-0000": "x"})
        self.reopen()
        rep = self.assert_sets(set())
        self.assertEqual(rep["tasks"]["T0"]["staged"], 1)

    def test_crash_after_commit_keeps_results(self):
        self.plan_inputs(3)
        tid, att, gen = self.run_attempt()
        self.led.stage_result(att, {"T0-0000": "result-T0-0000"})
        self.crash_at("after_commit")
        with self.assertRaises(RuntimeError):
            self.led.commit_result(att, gen)
        self.reopen()
        self.assert_sets({"T0-0000"})

    def test_crash_during_checkpoint_write_rolls_back_commit(self):
        self.plan_inputs(4)
        self.commit_some(["T0-0000"])
        self.led.requeue("T0")
        tid, att, gen = self.run_attempt()
        self.led.stage_result(att, {"T0-0001": "result-T0-0001"})
        self.crash_at("checkpoint_write")
        with self.assertRaises(RuntimeError):
            self.led.commit_result(att, gen)
        self.reopen()
        rep = self.assert_sets({"T0-0000"})
        self.assertEqual(rep["problems"], [])
        self.assertEqual(rep["tasks"]["T0"]["staged"], 1)

    def test_disk_full_on_artifact_write_loses_nothing(self):
        self.plan_inputs(3)
        self.commit_some(["T0-0000"])
        self.led.requeue("T0")
        tid, att, gen = self.run_attempt()
        self.led.stage_result(att, {"T0-0001": "result-T0-0001"})
        self.crash_at("artifact_write", OSError(28, "No space left on device"))
        with self.assertRaises(OSError):
            self.led.commit_result(att, gen)
        self.led.fault = None
        self.assertEqual(self.led.db.execute("SELECT COUNT(*) FROM results").fetchone()[0], 1)
        r = self.led.commit_result(att, gen)
        self.assertEqual(r["committed"], ["T0-0001"])
        self.assert_sets({"T0-0000", "T0-0001"})

    def test_rate_limit_and_network_loss_do_not_lose_results(self):
        self.plan_inputs(4)
        self.commit_some(["T0-0000"])
        for reason in ("NETWORK_LOST", "RATE_LIMIT"):
            self.led.requeue("T0")
            tid, att, gen = self.run_attempt()
            self.led.stage_result(att, {"T0-0001": "result-T0-0001"})
            self.led.mark_retry_wait(att, gen, reason, now=10, max_retries=5)
            self.assertEqual(self.led.db.execute("SELECT state FROM tasks").fetchone()[0], "RETRY_WAIT")
        kinds = [r[0] for r in self.led.db.execute("SELECT kind FROM errors ORDER BY id")]
        self.assertEqual(kinds, ["NETWORK_LOST", "RATE_LIMIT"])
        self.assertEqual(self.led.db.execute("SELECT COUNT(*) FROM results").fetchone()[0], 1)

    def test_version_change_on_resume_marks_stale_and_blocks_commit(self):
        self.plan_inputs(3)
        tid, att, gen = self.run_attempt()
        self.led.stage_result(att, {"T0-0000": "x"})
        self.reopen()
        rep = self.led.recover(100, self.expected, force=True, current_versions={"T0": {"source_version": "src2"}})
        self.assertEqual(rep["stale"], {"T0": "SOURCE_VERSION_CHANGED"})
        self.assertEqual(rep["tasks"]["T0"]["state"], "STALE")
        self.assertIsNone(self.led.lease("w", 101, 5))
        with self.assertRaises(LedgerError):
            self.led.commit_result(att, gen)
        self.assertEqual(self.led.db.execute("SELECT COUNT(*) FROM results").fetchone()[0], 0)

    def test_plan_digest_change_marks_plan_and_tasks_stale(self):
        self.plan_inputs(2)
        rep = self.led.recover(0, self.expected, plan_digests={"P": "other"})
        self.assertIn("T0", rep["stale"])
        self.assertTrue(any("plan digest" in p for p in rep["problems"]))
        self.assertEqual(self.led.db.execute("SELECT state FROM plans").fetchone()[0], "STALE")
        self.assertIsNone(self.led.lease("w", 0, 5))

    def test_missing_db_reference_blocks_task(self):
        self.plan_inputs(3)
        self.commit_some(["T0-0000"])
        self.led.db.execute("DELETE FROM artifacts")
        rep = self.led.recover(10, self.expected)
        self.assertEqual(rep["blocked"], {"T0": "ARTIFACT_REF_MISSING"})
        self.assertEqual(rep["tasks"]["T0"]["committed"], ["T0-0000"])
        self.assertEqual(self.led.db.execute("SELECT state FROM tasks").fetchone()[0], "BLOCKED")

    def test_corrupt_and_missing_artifact_block_task_results_kept(self):
        for mode in ("corrupt", "missing"):
            with self.subTest(mode=mode):
                self.fresh()
                self.led.close()
                self.art = Path(self.tmp.name) / f"art-{mode}"
                self.led = RunLedger(self.path, artifact_dir=self.art)
                self.plan_inputs(3)
                self.commit_some(["T0-0000"])
                f = next(self.art.glob("*.json"))
                if mode == "corrupt":
                    f.write_text("tampered")
                else:
                    f.unlink()
                rep = self.led.recover(10, self.expected)
                self.assertEqual(rep["blocked"], {"T0": "ARTIFACT_CORRUPT" if mode == "corrupt" else "ARTIFACT_MISSING"})
                self.assertEqual(self.led.db.execute("SELECT COUNT(*) FROM results").fetchone()[0], 1)

    def test_budget_model_approval_rechecks_block_and_preview_shows_waiting(self):
        for checks, reason in (({"budget": False}, "BUDGET_UNAVAILABLE"), ({"model_capable": False}, "MODEL_INCAPABLE"),
                               ({"approved": {"T0": False}}, "APPROVAL_MISSING")):
            with self.subTest(reason=reason):
                self.fresh()
                self.led.close()
                self.led = RunLedger(self.path, artifact_dir=self.art)
                self.plan_inputs(2)
                rep = self.led.recover(0, self.expected, checks=checks)
                self.assertEqual(rep["blocked"], {"T0": reason})
        self.fresh()
        self.led.create_plan("P", "pd", {"A": {"scope_digest": "s", "obligations": ["a"]},
                                         "B": {"scope_digest": "s", "obligations": ["b"], "depends_on": ["A"]}})
        rep = self.led.recover(0, {"A": {"a"}, "B": {"b"}})
        self.assertEqual(rep["waiting"], {"B": ["A"]})

    def test_checkpoint_input_digest_mismatch_and_sequence_gap_detected(self):
        self.plan_inputs(3)
        self.commit_some(["T0-0000"])
        self.led.db.execute("UPDATE checkpoints SET input_digest='forged'")
        self.led.db.execute("UPDATE checkpoints SET sequence=sequence+5")
        probs = self.led.recover(10, self.expected)["problems"]
        self.assertTrue(any("input digest" in p for p in probs))
        self.assertTrue(any("not contiguous" in p for p in probs))

    def test_startup_check_reports_orphan_rows(self):
        self.plan_inputs(2)
        self.led.db.execute("INSERT INTO results VALUES('GHOST','k','d','a','p')")
        self.assertTrue(any("result without task" in p for p in self.led.startup_check()))

    def test_independent_pass_has_no_prior_results_after_resume(self):
        self.plan_inputs(3)
        self.commit_some(["T0-0000"])
        self.reopen()
        self.led.recover(10, self.expected, force=True)
        ind = self.led.handoff_package("T0", "src1", "vp1", "c1", independent=True)
        self.assertNotIn("acceptedResultDigests", ind)
        self.assertNotIn("result-T0-0000", json.dumps(ind))
        self.assertNotIn(digest_of("result-T0-0000"), json.dumps(ind))


def peak_rss_bytes():
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        class PMC(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                        ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                        ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        psapi = ctypes.WinDLL("psapi", use_last_error=True)
        k32.GetCurrentProcess.restype = wintypes.HANDLE
        psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(PMC), wintypes.DWORD]
        pmc = PMC()
        pmc.cb = ctypes.sizeof(pmc)
        if not psapi.GetProcessMemoryInfo(k32.GetCurrentProcess(), ctypes.byref(pmc), pmc.cb):
            return None
        return pmc.PeakWorkingSetSize
    import resource
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return rss if sys.platform == "darwin" else rss * 1024


def bench(pages):
    """Run in a fresh process so peak RSS is attributable to this size only."""
    tmp = tempfile.mkdtemp()
    path = Path(tmp) / "ledger.db"
    tasks, per = pages // 10, 20
    exp = {f"T{i:03d}": set(keys(per, f"T{i:03d}")) for i in range(tasks)}
    led = RunLedger(path, artifact_dir=Path(tmp) / "art")
    t0 = time.perf_counter()
    led.create_plan("P", "pd", {t: {"scope_digest": "s", "obligations": sorted(k)} for t, k in exp.items()})
    t_plan = time.perf_counter() - t0
    done = 0
    for _ in range(tasks // 2):
        tid, att, gen = led.lease("w", 0, 10)
        led.start(att, gen)
        ks = sorted(exp[tid])[:per // 2]
        led.stage_result(att, {k: f"result-{k}" for k in ks})
        led.commit_result(att, gen)
        done += len(ks)
    for _ in range(max(1, tasks // 10)):  # live leases with staged results at the moment of failure
        got = led.lease("w2", 0, 10)
        if got:
            led.start(got[1], got[2])
            led.stage_result(got[1], {sorted(exp[got[0]])[-1]: "staged-only"})
    cps = led.timings["checkpoint"]
    led.close()
    t1 = time.perf_counter()
    led = RunLedger(path, artifact_dir=Path(tmp) / "art")
    state = led.restore()
    t_restore = time.perf_counter() - t1
    t2 = time.perf_counter()
    rep = led.recover(0, exp, force=True)
    t_fail = time.perf_counter() - t2
    union = {k for t in rep["tasks"].values() for k in t["committed"] + t["remaining"]}
    resub = sum(len(t["remaining"]) for t in rep["tasks"].values())
    led.close()
    size = sum(f.stat().st_size for f in Path(tmp).glob("ledger.db*"))
    import platform
    out = {"pages": pages, "plan_s": t_plan, "plan_restore_s": t_restore,
           "checkpoint_mean_s": sum(cps) / len(cps), "checkpoint_max_s": max(cps), "checkpoints": len(cps),
           "failure_recovery_s": t_fail, "peak_rss_bytes": peak_rss_bytes(), "db_bytes": size,
           "artifact_bytes": sum(f.stat().st_size for f in (Path(tmp) / "art").glob("*")),
           "resubmit": resub, "expected_resubmit": tasks * per - done, "sets_equal": union == set().union(*exp.values()),
           "problems": rep["problems"], "restored_tasks": len(state),
           "env": {"platform": platform.platform(), "python": platform.python_version(),
                   "sqlite": sqlite3.sqlite_version, "cpus": os.cpu_count(), "machine": platform.machine()}}
    print(json.dumps(out))


class ScaleBenchmark(unittest.TestCase):
    def test_measure_each_size_in_separate_process(self):
        for pages in (500, 1000, 2000):
            with self.subTest(pages=pages):
                p = subprocess.run([sys.executable, str(Path(__file__).resolve()), "--bench", str(pages)],
                                   capture_output=True, text=True, timeout=300)
                self.assertEqual(p.returncode, 0, p.stderr)
                m = json.loads(p.stdout.strip().splitlines()[-1])
                print(p.stdout.strip())
                self.assertTrue(m["sets_equal"])
                self.assertEqual(m["problems"], [])
                self.assertEqual(m["resubmit"], m["expected_resubmit"])
                self.assertGreater(m["checkpoints"], 0)
                self.assertGreater(m["checkpoint_mean_s"], 0)
                self.assertIsNotNone(m["peak_rss_bytes"])
                self.assertGreater(m["peak_rss_bytes"], 0)
                self.assertIn("python", m["env"])


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--bench":
        bench(int(sys.argv[2]))
    else:
        unittest.main()
