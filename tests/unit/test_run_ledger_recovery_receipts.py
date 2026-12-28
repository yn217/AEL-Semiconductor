"""SEC-011 crash-after-commit replay and integrity recovery checks."""
from pathlib import Path
import sqlite3
from concurrent.futures import ThreadPoolExecutor
import tempfile
import unittest

from run_ledger import LedgerError, RunLedger


class RecoveryReceiptTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "ledger.sqlite"
        self.ledger = RunLedger(self.path)
        self.addCleanup(lambda: self.ledger.close())
        self.ledger.create_plan("P", "plan-digest", {
            "T": {"scope_digest": "scope", "obligations": ["a", "b"], "input_manifest": {"version": 1}}
        })
        _, self.attempt, self.generation = self.ledger.lease("worker", 10, 5)
        self.ledger.start(self.attempt, self.generation)

    def test_replay_after_commit_is_durable_and_conflicting_replay_is_quarantined(self):
        payload = {"a": "one", "b": "two"}
        self.ledger.stage_result(self.attempt, payload)
        def crash(point):
            if point == "after_commit":
                raise RuntimeError("connection lost after commit")
        self.ledger.fault = crash
        with self.assertRaises(RuntimeError):
            self.ledger.commit_result(self.attempt, self.generation, now=12)
        self.ledger.close()
        self.ledger = RunLedger(self.path)
        self.ledger.stage_result(self.attempt, payload)
        replay = self.ledger.commit_result(self.attempt, self.generation, now=100)
        self.assertEqual(replay["committed"], ["a", "b"])
        with self.assertRaises(LedgerError):
            self.ledger.stage_result(self.attempt, {"a": "different", "b": "two"})
        with self.assertRaises(LedgerError):
            self.ledger.commit_result(self.attempt, self.generation + 1)
        self.assertEqual(self.ledger.db.execute("SELECT COUNT(*) FROM results").fetchone()[0], 2)
        self.assertEqual(self.ledger.db.execute("SELECT COUNT(*) FROM conflicts").fetchone()[0], 1)
        self.assertEqual(self.ledger.db.execute("SELECT COUNT(*) FROM checkpoints").fetchone()[0], 1)

    def test_recovery_excludes_corrupt_result_and_blocks_dispatch(self):
        self.ledger.stage_result(self.attempt, {"a": "one"})
        self.ledger.commit_result(self.attempt, self.generation, now=12)
        self.ledger.db.execute("UPDATE results SET payload='tampered' WHERE key='a'")
        report = self.ledger.recover(20, {"T": {"a", "b"}})
        self.assertEqual(report["tasks"]["T"]["committed"], [])
        self.assertEqual(report["tasks"]["T"]["remaining"], ["a", "b"])
        self.assertEqual(report["blocked"]["T"], "RESULT_INTEGRITY_FAILED")
        self.assertIsNone(self.ledger.lease("other", 21, 5))
        self.assertEqual(self.ledger.db.execute("SELECT COUNT(*) FROM results").fetchone()[0], 1)

    def test_expired_worker_cannot_commit_before_sweep(self):
        self.ledger.stage_result(self.attempt, {"a": "one"})
        with self.assertRaises(LedgerError):
            self.ledger.commit_result(self.attempt, self.generation, now=16)
        with self.assertRaises(LedgerError):
            self.ledger.heartbeat(self.attempt, self.generation, now=16, ttl=5)
        self.assertEqual(self.ledger.db.execute("SELECT COUNT(*) FROM results").fetchone()[0], 0)

    def test_corrupt_checkpoint_blocks_recovery(self):
        self.ledger.stage_result(self.attempt, {"a": "one"})
        self.ledger.commit_result(self.attempt, self.generation, now=12)
        self.ledger.db.execute("UPDATE checkpoints SET result_artifact_refs='invalid'")
        report = self.ledger.recover(20, {"T": {"a", "b"}})
        self.assertEqual(report["blocked"]["T"], "CHECKPOINT_INTEGRITY_FAILED")
        self.assertTrue(any("checkpoint artifact refs" in p for p in report["problems"]))

    def test_readonly_preview_pages_without_changing_execution(self):
        reader = RunLedger.open_readonly(self.path)
        try:
            first = reader.preview_task("T", limit=1)
            second = reader.preview_task("T", offset=first["nextOffset"], limit=1)
            self.assertEqual(first["remaining"], ["a"])
            self.assertEqual(second["remaining"], ["b"])
            self.assertIsNone(second["nextOffset"])
            self.assertEqual(first["attempts"][0]["state"], "RUNNING")
            with self.assertRaises(sqlite3.OperationalError):
                reader.db.execute("UPDATE tasks SET state='FAILED'")
        finally:
            reader.close()
        self.assertEqual(self.ledger.db.execute("SELECT state FROM tasks").fetchone()[0], "RUNNING")

    def test_recovery_does_not_expire_other_tasks(self):
        self.ledger.create_plan("P2", "other", {"U": {"scope_digest": "s", "obligations": ["x"]}})
        _, attempt, generation = self.ledger.lease("other", 10, 5, task_id="U")
        self.ledger.start(attempt, generation)
        self.ledger.recover(20, {"T": {"a", "b"}}, force=True)
        self.assertEqual(self.ledger.db.execute("SELECT state FROM tasks WHERE task_id='U'").fetchone()[0],
                         "RUNNING")

    def test_concurrent_artifacts_are_immutable_and_corruption_is_rejected(self):
        self.ledger.artifact_dir = Path(self.temp.name) / "artifacts"
        with ThreadPoolExecutor(max_workers=4) as pool:
            refs = list(pool.map(self.ledger.put_artifact, ["same payload"] * 8))
        self.assertEqual(len(set(refs)), 1)
        artifact = next(self.ledger.artifact_dir.glob("*.json"))
        artifact.write_text("corrupt", encoding="utf8")
        with self.assertRaises(LedgerError):
            self.ledger.put_artifact("same payload")


if __name__ == "__main__":
    unittest.main()
