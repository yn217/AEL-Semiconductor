from pathlib import Path
from tempfile import TemporaryDirectory
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from unit.test_ai_generation_queue import RUN, KEYS, ANCH, T, good, process_batch
import exploration_queue as q
from ai_generation_queue import counts, start_run


class GenerationPauseRecovery(unittest.TestCase):
    def test_crash_during_drain_pause_recovers_without_dispatch(self):
        with TemporaryDirectory() as folder:
            path = str(Path(folder) / 'queue.sqlite')
            conn = q.open_queue(path)
            start_run(conn, RUN, KEYS, T(0))
            for n in range(10):
                process_batch(conn, 'G', f'first{n}', T(1), T(30), good, ANCH)
            leases = [q.acquire(conn, 'G', f'dead{n}', T(2), T(10)) for n in range(5)]
            self.assertEqual(q.pause(conn, 'G', T(3)), 'pausing')
            conn.close()

            conn = q.open_queue(path)
            try:
                self.assertEqual(q.recover_expired_leases(conn, 'G', T(5)), 0)
                self.assertEqual(q.recover_expired_leases(conn, 'G', T(11)), 5)
                self.assertEqual(q.recover_expired_leases(conn, 'G', T(11)), 0)
                self.assertEqual(conn.execute("SELECT state FROM exploration_run").fetchone()[0], 'paused')
                self.assertEqual((counts(conn, 'G')['targetsProcessed'], counts(conn, 'G')['unprocessed']), (50, 70))
                with self.assertRaises(q.QueueError):
                    q.acquire(conn, 'G', 'premature', T(11), T(30))
                with self.assertRaises(q.QueueError):
                    q.commit_item(conn, 'G', leases[0]['targetKey'], 'dead0', 'needs_review', T(12), '[]')
                q.resume(conn, 'G', T(12))
                n = 0
                while process_batch(conn, 'G', f'rest{n}', T(12), T(30), good, ANCH):
                    n += 1
                self.assertEqual((counts(conn, 'G')['targetsProcessed'], counts(conn, 'G')['humanApproved']), (120, 0))
                self.assertEqual(conn.execute('SELECT COUNT(*) FROM exploration_item WHERE attempts=2').fetchone()[0], 5)
                self.assertEqual(conn.execute("SELECT COUNT(*) FROM exploration_attempt WHERE result='expired'").fetchone()[0], 5)
            finally:
                conn.close()

    def test_resume_recovers_expired_drain_leases(self):
        conn = q.open_queue()
        self.addCleanup(conn.close)
        start_run(conn, RUN, KEYS[:1], T(0))
        q.acquire(conn, 'G', 'dead', T(1), T(5))
        q.pause(conn, 'G', T(2))
        q.resume(conn, 'G', T(6))
        lease = q.acquire(conn, 'G', 'new', T(6), T(20))
        self.assertEqual(lease['attempt'], 2)
        with self.assertRaises(q.QueueError):
            q.commit_item(conn, 'G', lease['targetKey'], 'dead', 'needs_review', T(7), '[]')
