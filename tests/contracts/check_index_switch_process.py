"""Exercise index publication across real process termination and lock contention."""
import os
from pathlib import Path
import queue
import subprocess
import sys
import tempfile
import threading
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "src"), str(ROOT / "compat/python")]
from check_index_migration import build
from sael.project import index_migration as im


def worker(mode, phase, live, stage):
    live, stage = Path(live), Path(stage)
    if mode == "lock":
        with im._switch_lock(live):
            print("ready", flush=True)
            sys.stdin.read()
        return
    replace = os.replace

    def gated_replace(source, destination):
        if Path(destination) == live:
            if phase == "after":
                replace(source, destination)
            print("ready", flush=True)
            sys.stdin.read()
            if phase == "after":
                return
        return replace(source, destination)

    im.os.replace = gated_replace
    if mode == "activate":
        im.activate(live, stage)
    else:
        im.rollback(live)


class IndexSwitchProcess(unittest.TestCase):
    def start_worker(self, mode, phase, live, stage):
        proc = subprocess.Popen(
            [sys.executable, str(Path(__file__).resolve()), "--worker", mode, phase, str(live), str(stage)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )

        def stop():
            if proc.poll() is None:
                proc.kill()
            proc.communicate(timeout=10)

        self.addCleanup(stop)
        output = queue.Queue()
        threading.Thread(target=lambda: output.put(proc.stdout.readline()), daemon=True).start()
        self.assertEqual(output.get(timeout=15).strip(), "ready")
        return proc

    def test_lock_contention_and_release(self):
        with tempfile.TemporaryDirectory() as folder:
            live, stage = Path(folder) / "live.db", Path(folder) / "stage.db"
            build(live, False)
            im.migrate_index(live, stage)
            proc = self.start_worker("lock", "before", live, stage)
            try:
                with self.assertRaisesRegex(im.MigrationRejected, "switch_busy"):
                    im.activate(live, stage)
            finally:
                proc.kill()
                proc.wait(timeout=10)
            im.activate(live, stage)
            self.assertEqual(im.classify(live), "m2_typed")

    def test_killed_publication_can_be_retried(self):
        for mode in ("activate", "rollback"):
            for phase in ("before", "after"):
                with self.subTest(mode=mode, phase=phase), tempfile.TemporaryDirectory() as folder:
                    live, stage = Path(folder) / "live.db", Path(folder) / "stage.db"
                    build(live, False)
                    old = live.read_bytes()
                    im.migrate_index(live, stage)
                    typed = stage.read_bytes()
                    if mode == "rollback":
                        im.activate(live, stage)
                    proc = self.start_worker(mode, phase, live, stage)
                    proc.kill()
                    proc.wait(timeout=10)
                    expected = (old if phase == "before" else typed) if mode == "activate" else (typed if phase == "before" else old)
                    self.assertEqual(live.read_bytes(), expected)
                    if mode == "activate":
                        self.assertEqual(im._prev(live).read_bytes(), old)
                        im.activate(live, stage)
                        self.assertEqual(live.read_bytes(), typed)
                        im.activate(live, stage)
                    else:
                        self.assertEqual(im._rolled_back(live).read_bytes(), typed)
                        im.rollback(live)
                        self.assertEqual(live.read_bytes(), old)
                        im.rollback(live)


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--worker":
        worker(*sys.argv[2:])
    else:
        unittest.main()
