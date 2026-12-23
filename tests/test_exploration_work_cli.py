"""D16: acquire / commit / finalize through the product entry (sael.py), with restarts, lease expiry and lost responses."""
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import shutil
import sqlite3
import subprocess
import sys
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_combination_skeletons import fixture
import exploration_queue as queue
import model_loader

ROOT = Path(__file__).resolve().parents[1]


class Project:
    def __init__(self, temp):
        self.dir = Path(temp) / "fifo"
        shutil.copytree(ROOT / "examples/sync_fifo", self.dir)
        model = model_loader.load(self.dir)
        _, entries, _, _ = fixture()
        anchors = [r["id"] for r in model.by_kind["Anchor"] if r["id"] in model.resolved]
        names = {"snap-fixture": model.snapshot_id, "COMP-FIFO": "CMP-FIFO", "ANC-REQ-007": anchors[0], "ANC-REQ-004": anchors[1]}

        def replace(v):
            if isinstance(v, str):
                return names.get(v, v)
            if isinstance(v, list):
                return [replace(x) for x in v]
            if isinstance(v, dict):
                return {k: replace(x) for k, x in v.items()}
            return v

        (self.dir / "analysis").mkdir(exist_ok=True)
        (self.dir / "analysis/catalog-test.json").write_text(json.dumps(dict(catalog=replace(entries), cases=[])), encoding="utf8")
        self.db = self.dir / ".sael-workbench/operation-exploration.sqlite"

    def run(self, extra, ok=True):
        command = [sys.executable, "-B", str(ROOT / "sael.py"), "--project", str(self.dir), "--format", "json",
                   "combination-explore", "--input", "analysis/catalog-test.json", "--kind", "ordered_pair",
                   "--all-operations", "--run-id", "R"] + extra
        done = subprocess.run(command, capture_output=True, text=True, encoding="utf8")
        if ok:
            self.assertion.assertEqual(done.returncode, 0, done.stdout + done.stderr)
            return json.loads(done.stdout)["data"]
        self.assertion.assertNotEqual(done.returncode, 0)
        return done

    def work(self, request, action, *extra, ok=True):
        return self.run(["--work", action, "--request-id", request, *extra], ok)

    def rows(self, sql):
        with closing(sqlite3.connect(self.db)) as conn:
            return conn.execute(sql).fetchall()


class WorkCliTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.p = Project(self.temp.name)
        self.p.assertion = self
        self.p.run(["--size", "4"])                      # register all 4 targets

    def test_each_process_restart_resumes_work_and_the_run_completes_once(self):
        keys = []
        for n in range(4):                               # every call is a new process = a restart
            got = self.p.work(f"a{n}", "acquire", "--token", f"t{n}")["response"]["item"]
            keys.append(got["targetKey"])
            done = self.p.work(f"c{n}", "commit", "--token", f"t{n}", "--target-key", got["targetKey"], "--result", "proposed",
                               "--work-output", "{}")
            self.assertEqual(done["response"]["status"], "proposed")
        self.assertEqual(len(set(keys)), 4)
        self.assertIsNone(self.p.work("a-end", "acquire", "--token", "t-end")["response"]["item"])
        final = self.p.work("f1", "finalize")
        self.assertEqual(final["response"]["state"], "completed")
        self.assertEqual(final["progress"]["items"], {"proposed": 4})

    def test_lost_response_resend_returns_the_same_lease_and_effect_stays_single(self):
        first = self.p.work("a1", "acquire", "--token", "t1")
        again = self.p.work("a1", "acquire", "--token", "t1")
        self.assertEqual(first["response"], again["response"])
        self.assertEqual(self.p.rows("SELECT attempts FROM exploration_item WHERE status='running'"), [(1,)])
        self.assertEqual(self.p.rows("SELECT COUNT(*) FROM exploration_attempt"), [(1,)])
        self.assertEqual(self.p.rows("SELECT COUNT(*) FROM work_request"), [(1,)])
        key = first["response"]["item"]["targetKey"]
        args = ["--token", "t1", "--target-key", key, "--result", "proposed", "--work-output", "{}"]
        self.p.work("c1", "commit", *args)
        self.p.work("c1", "commit", *args)               # resend after the lost reply
        self.assertEqual(self.p.rows("SELECT COUNT(*) FROM exploration_attempt WHERE result='proposed'"), [(1,)])

    def test_receipt_lost_after_the_effect_is_recovered_with_a_new_request_id(self):
        first = self.p.work("a1", "acquire", "--token", "t1")
        retried = self.p.work("a1-new-id", "acquire", "--token", "t1")   # same token: same lease, no second target
        self.assertEqual(first["response"]["item"], retried["response"]["item"])
        self.assertEqual(self.p.rows("SELECT COUNT(*) FROM exploration_item WHERE status='running'"), [(1,)])
        key = first["response"]["item"]["targetKey"]
        args = ["--token", "t1", "--target-key", key, "--result", "failed"]
        self.p.work("c1", "commit", *args)
        self.p.work("c1-new-id", "commit", *args)
        self.assertEqual(self.p.rows("SELECT attempts, status FROM exploration_item WHERE target_key='%s'" % key), [(1, "failed")])

    def test_expired_lease_is_reacquired_once_and_the_late_worker_is_refused(self):
        lost = self.p.work("a1", "acquire", "--token", "dead", "--lease-seconds", "1")["response"]["item"]
        time.sleep(2.2)
        again = self.p.work("a2", "acquire", "--token", "alive", "--lease-seconds", "60")["response"]["item"]
        self.assertEqual((again["targetKey"], again["attempt"]), (lost["targetKey"], 2))
        late = self.p.work("c-late", "commit", "--token", "dead", "--target-key", lost["targetKey"], "--result", "proposed", ok=False)
        self.assertIn("Lease is not held", late.stderr + late.stdout)
        self.p.work("c-ok", "commit", "--token", "alive", "--target-key", lost["targetKey"], "--result", "proposed")
        self.assertEqual(self.p.rows("SELECT COUNT(*) FROM exploration_item WHERE status='proposed'"), [(1,)])
        self.assertEqual(self.p.rows("SELECT COUNT(*) FROM work_request WHERE request_id='c-late'"), [(0,)])
        self.assertEqual(self.p.rows("SELECT next_ordinal, exhausted FROM exploration_run"), [("4", 1)])   # cursor unchanged

    def test_conflicting_request_id_and_missing_arguments_are_refused(self):
        self.p.work("a1", "acquire", "--token", "t1")
        clash = self.p.work("a1", "acquire", "--token", "t2", ok=False)
        self.assertIn("different content", clash.stderr + clash.stdout)
        self.assertEqual(self.p.rows("SELECT COUNT(*) FROM exploration_item WHERE status='running'"), [(1,)])
        self.p.run(["--work", "acquire", "--token", "t3"], ok=False)                      # no request id
        self.p.work("a-bad", "acquire", "--token", "t3", "--lease-seconds", "0", ok=False)
        self.p.work("c-bad", "commit", "--token", "t1", "--target-key", "nope", "--result", "proposed", ok=False)

    def test_finalize_with_unfinished_work_is_partial_and_a_token_cannot_be_reused(self):
        self.p.work("a1", "acquire", "--token", "t1")
        self.assertEqual(self.p.work("f1", "finalize")["response"]["state"], "partial")
        reuse = self.p.work("a2", "acquire", "--token", "t1", "--lease-seconds", "30")["response"]["item"]
        self.assertEqual(reuse["attempt"], 1)            # same token = the same lease handed back, never a second target


class RunStateTests(unittest.TestCase):
    def test_acquire_refused_while_pausing_paused_canceling_or_canceled(self):
        t = ["2026-12-23T00:00:%02dZ" % n for n in range(30)]
        for state in ("pausing", "paused", "canceling", "canceled", "stale"):
            conn = queue.open_queue()
            queue.create_run(conn, dict(runId="R", projectId="P", snapshotId="S", profileId="d", planId="R", planRevision=1,
                                        inputDigest="x", total="2"), t[0])
            queue.save_page(conn, "R", "0", [("0", "A"), ("1", "B")], "2", True, t[1])
            held = queue.acquire(conn, "R", "w", t[1], t[20])
            conn.execute("UPDATE exploration_run SET state=? WHERE run_id='R'", (state,))
            with self.assertRaises(queue.QueueError, msg=state):
                queue.acquire(conn, "R", "w2", t[2], t[20])
            if state in ("pausing", "canceling"):         # a live lease may still finish legitimately
                queue.commit_item(conn, "R", held["targetKey"], "w", "proposed", t[3], "{}")
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM exploration_item WHERE status='queued'").fetchone()[0], 1)
            conn.close()


if __name__ == "__main__":
    unittest.main()
