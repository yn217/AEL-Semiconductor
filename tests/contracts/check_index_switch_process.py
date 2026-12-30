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
from sael.server import snapshot_index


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
                with self.assertRaises(snapshot_index.IndexBusy):
                    snapshot_index.build_index(live, {}, {})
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

    def test_build_holds_switch_lock_until_publication(self):
        with tempfile.TemporaryDirectory() as folder:
            live, stage = Path(folder) / "live.db", Path(folder) / "stage.db"
            build(live, False)
            im.migrate_index(live, stage)
            snap = dict(snapshot_id="S2", project_id="P", revision="r", dirty=0,
                        profile_id="default", profile_digest="d", parser_version="1",
                        schema_version=1, created_at="now")

            def attempt_switch():
                with self.assertRaisesRegex(im.MigrationRejected, "switch_busy"):
                    im.activate(live, stage)
                with self.assertRaisesRegex(im.MigrationRejected, "switch_busy"):
                    im.rollback(live)

            snapshot_index.build_index(live, snap, {}, before_publish=attempt_switch)
            self.assertTrue(stage.exists())

    def test_reindex_preserves_migration_backup_and_retained_snapshots(self):
        with tempfile.TemporaryDirectory() as folder:
            live, stage = Path(folder) / "live.db", Path(folder) / "stage.db"
            build(live, False)
            old = live.read_bytes()
            im.migrate_index(live, stage)
            im.activate(live, stage)
            snap = dict(snapshot_id="S2", project_id="P", revision="r", dirty=0,
                        profile_id="default", profile_digest="d", parser_version="1",
                        schema_version=1, created_at="now")
            snapshot_index.build_index(live, snap, {})
            self.assertEqual(len(snapshot_index.list_records(live, "S", b"key")["items"]), 2)
            snapshot_index.build_index(live, dict(snap, snapshot_id="S3"), {})
            self.assertEqual(im._prev(live).read_bytes(), old)
            with self.assertRaises(snapshot_index.SnapshotGone):
                snapshot_index.list_records(live, "S", b"key")
            self.assertEqual(snapshot_index.list_records(live, "S2", b"key")["items"], [])
            with self.assertRaisesRegex(im.MigrationRejected, "live_not_typed|migration_basis_changed"):
                im.rollback(live)

    def test_existing_snapshot_previous_does_not_block_migration(self):
        with tempfile.TemporaryDirectory() as folder:
            live, stage = Path(folder) / "live.db", Path(folder) / "stage.db"
            build(live, False)
            old = live.read_bytes()
            previous = snapshot_index._prev(live)
            previous.write_bytes(b"existing snapshot")
            im.migrate_index(live, stage)
            im.activate(live, stage)
            self.assertEqual(previous.read_bytes(), b"existing snapshot")
            im.rollback(live)
            self.assertEqual(live.read_bytes(), old)
            self.assertEqual(previous.read_bytes(), b"existing snapshot")

    def test_legacy_migration_backup_can_be_rolled_back(self):
        with tempfile.TemporaryDirectory() as folder:
            live, stage = Path(folder) / "live.db", Path(folder) / "stage.db"
            build(live, False)
            old = live.read_bytes()
            im.migrate_index(live, stage)
            im.activate(live, stage)
            os.replace(im._prev(live), snapshot_index._prev(live))
            im.rollback(live)
            self.assertEqual(live.read_bytes(), old)


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--worker":
        worker(*sys.argv[2:])
    else:
        unittest.main()
