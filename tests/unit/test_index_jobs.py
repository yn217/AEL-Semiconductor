"""Cooperative index cancellation leaves the last published snapshot intact."""
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Event, Thread
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from http.server import ThreadingHTTPServer
from urllib.request import Request, urlopen
import json
import shutil
import sqlite3
from contextlib import closing

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import serve
import source_index


class IndexJobTests(unittest.TestCase):
    def test_cancel_at_unchanged_signature_does_not_finish_as_success(self):
        with TemporaryDirectory() as temporary:
            state = serve.State(SimpleNamespace(project=Path(temporary),
                task_cache=Path(temporary) / "jobs.sqlite"))
            published = SimpleNamespace(snapshot_id="published")
            state.versions, state.stamp = (published,), {"same": 1}
            cancel = Event()
            state.index_cancel = cancel

            def signature(*args, **kwargs):
                cancel.set()
                return state.stamp

            with patch.object(state, "signature", side_effect=signature):
                with self.assertRaises(source_index.IndexCancelled):
                    state.refresh(cancel_event=cancel)
            self.assertIs(state.versions[0], published)
            cancel.clear()
            with patch.object(state, "signature", return_value=state.stamp):
                self.assertIs(state.refresh(cancel_event=cancel), published)
            self.assertIsNone(state.index_cancel)

    def test_failed_job_persistence_keeps_attached_model(self):
        with TemporaryDirectory() as temporary:
            state = serve.State(SimpleNamespace(project=Path(temporary),
                task_cache=Path(temporary) / "jobs.sqlite"))
            previous = SimpleNamespace(snapshot_id="old")
            state._attached_task_model = previous
            state.task_jobs["job"] = dict(snapshotId="old", state="completed", _task={})
            with patch.object(state, "_persist_rtl_job_locked", side_effect=OSError("disk full")):
                with self.assertRaises(OSError):
                    state._attach_task_models(SimpleNamespace(snapshot_id="new"))
            self.assertIs(state._attached_task_model, previous)

    def test_failed_task_attachment_keeps_previous_publication(self):
        with TemporaryDirectory() as temporary:
            state = serve.State(SimpleNamespace(project=ROOT / "examples/sync_fifo",
                task_cache=Path(temporary) / "jobs.sqlite"))
            model = serve.model_loader.load(state.project, state.profile)
            previous = SimpleNamespace(snapshot_id="previous")
            state.versions = (previous,)
            state.stamp = {"previous": 1}
            with patch.object(state, "_attach_task_models", side_effect=OSError("disk full")):
                with self.assertRaises(OSError):
                    state.publish(model)
            self.assertEqual(state.versions, (previous,))
            self.assertEqual(state.stamp, {"previous": 1})

    def test_status_poll_coalesces_slow_tree_probe(self):
        with TemporaryDirectory() as temporary:
            state = serve.State(SimpleNamespace(project=Path(temporary),
                task_cache=Path(temporary) / "jobs.sqlite"))
            state.versions = (SimpleNamespace(snapshot_id="published"),)
            state.stamp = {"current": 1}
            entered, release = Event(), Event()

            def slow_signature(_model):
                entered.set()
                if not release.wait(timeout=3):
                    raise TimeoutError("probe was not released")
                return state.stamp

            with patch.object(state, "signature", side_effect=slow_signature) as signature:
                try:
                    state.poll()
                    self.assertTrue(entered.wait(timeout=2))
                    state.checked = 0
                    state.poll()
                    self.assertEqual(signature.call_count, 1)
                finally:
                    release.set()
                    state.probe_thread.join(timeout=3)
            self.assertFalse(state.probing)
            self.assertFalse(state.busy)

    def test_deleted_and_restored_artifact_refreshes(self):
        with TemporaryDirectory() as temporary:
            project = Path(temporary) / "project"
            shutil.copytree(ROOT / "examples/sync_fifo", project)
            state = serve.State(SimpleNamespace(project=project,
                task_cache=Path(temporary) / "jobs.sqlite"))
            initial = state.refresh()
            path = project / "rtl/sync_fifo.sv"
            original = path.read_bytes()
            path.unlink()
            self.assertNotEqual(state.signature(initial), state.stamp)
            with self.assertRaises(serve.SourceUnavailable):
                state.refresh()
            self.assertIs(state.versions[0], initial)
            job_id = state._start_index_job(force=True)
            state.index_thread.join(timeout=15)
            self.assertFalse(state.index_thread.is_alive())
            self.assertEqual(state.index_job(job_id)["state"], "failed")
            self.assertIn("登録原文", state.index_job(job_id)["message"])
            self.assertIs(state.versions[0], initial)
            path.write_bytes(original)
            self.assertNotEqual(state.signature(initial), state.stamp)
            restored = state.refresh()
            self.assertEqual(restored.snapshot_id, initial.snapshot_id)

    def test_published_source_stays_readable_after_file_removal(self):
        with TemporaryDirectory() as temporary:
            project = Path(temporary) / "project"
            shutil.copytree(ROOT / "examples/sync_fifo", project)
            state = serve.State(SimpleNamespace(project=project,
                task_cache=Path(temporary) / "jobs.sqlite"))
            initial = state.refresh()
            artifact, src = next((key, src) for key, src in initial.sources.items()
                                 if src.path.name == "sync_fifo.sv")
            (project / "rtl/sync_fifo.sv").unlink()
            self.assertIsNotNone(state.source_for(artifact, src.hash))
            self.assertIsNone(state.source_for(artifact, "0" * 64))

    def _published_state(self, temporary):
        project = Path(temporary) / "project"
        shutil.copytree(ROOT / "examples/sync_fifo", project)
        state = serve.State(SimpleNamespace(project=project,
            task_cache=Path(temporary) / "jobs.sqlite"))
        return project, state, state.refresh()

    def test_exception_during_reindex_keeps_published_snapshot(self):
        with TemporaryDirectory() as temporary:
            _project, state, initial = self._published_state(temporary)
            stamp = state.stamp
            with patch.object(serve.model_loader, "load", side_effect=RuntimeError("boom")):
                job_id = state._start_index_job(force=True)
                state.index_thread.join(timeout=15)
            self.assertFalse(state.index_thread.is_alive())
            self.assertEqual(state.index_job(job_id)["state"], "failed")
            self.assertEqual(state.index_state, "failed")
            self.assertTrue(state.problem)
            self.assertFalse(state.busy)
            self.assertIs(state.versions[0], initial)
            self.assertEqual(len(state.versions), 1)
            self.assertEqual(state.stamp, stamp)

    def test_sidecar_change_during_archive_pin_blocks_publication(self):
        with TemporaryDirectory() as temporary:
            project, state, initial = self._published_state(temporary)
            old_stamp = state.stamp
            spec = project / 'specs/fifo.md'
            spec.write_bytes(spec.read_bytes() + b'\ninitial edit\n')
            sidecar = project / '.sael/requirements/REQ-FIFO-006.json'
            pin = state.archive.pin
            changed = False

            def pin_and_edit(*args, **kwargs):
                nonlocal changed
                result = pin(*args, **kwargs)
                if not changed:
                    sidecar.write_bytes(sidecar.read_bytes() + b'\n')
                    changed = True
                return result

            with patch.object(state.archive, 'pin', side_effect=pin_and_edit):
                with self.assertRaises(source_index.Changed):
                    state.refresh()
            self.assertTrue(changed)
            self.assertIs(state.versions[0], initial)
            self.assertEqual(state.stamp, old_stamp)

    def test_sidecar_change_during_attachment_blocks_publication(self):
        with TemporaryDirectory() as temporary:
            project, state, initial = self._published_state(temporary)
            stamp = state.stamp
            spec = project / 'specs/fifo.md'
            spec.write_bytes(spec.read_bytes() + b'\ninitial edit\n')
            sidecar = project / '.sael/requirements/REQ-FIFO-006.json'
            attach = state._attach_task_models

            def attach_and_edit(model):
                attach(model)
                sidecar.write_bytes(sidecar.read_bytes() + b'\n')

            with patch.object(state, '_attach_task_models', side_effect=attach_and_edit):
                with self.assertRaises(source_index.Changed):
                    state.refresh()
            self.assertIs(state.versions[0], initial)
            self.assertEqual(state.stamp, stamp)

    def test_attachment_failure_rolls_back_jobs_and_checkpoint_writes(self):
        with TemporaryDirectory() as temporary:
            path = Path(temporary) / 'jobs.sqlite'
            state = serve.State(SimpleNamespace(project=Path(temporary), task_cache=path))
            job = dict(snapshotId='old', state='completed', _task={})
            state.task_jobs['job'] = job
            previous = SimpleNamespace(snapshot_id='old')
            state._attached_task_model = previous
            with closing(sqlite3.connect(path)) as db, db:
                db.execute('CREATE TABLE attachment_probe (value TEXT)')
            with self.assertRaises(source_index.Changed):
                with state._attachment_transaction():
                    state._attachment_db.execute('INSERT INTO attachment_probe VALUES (?)', ('new',))
                    state.pattern_checkpoints.save('probe', {'state': 'stale'}, {}, {'version': 1},
                                                   connection=state._attachment_db)
                    job.update(state='stale')
                    state._attached_task_model = SimpleNamespace(snapshot_id='new')
                    raise source_index.Changed('input changed')
            self.assertEqual(job['state'], 'completed')
            self.assertIs(state._attached_task_model, previous)
            self.assertEqual(state.pattern_checkpoints.summaries(), [])
            with closing(sqlite3.connect(path)) as db:
                self.assertEqual(db.execute('SELECT * FROM attachment_probe').fetchall(), [])

    def test_new_snapshot_is_published_only_after_success(self):
        with TemporaryDirectory() as temporary:
            project, state, initial = self._published_state(temporary)
            path = project / "specs/fifo.md"
            path.write_bytes(path.read_bytes() + b"\n\nappended\n")
            observed = []
            real_load = serve.model_loader.load
            real_publish = state.publish

            def load(*args, **kwargs):
                observed.append(("load", state.versions[0]))
                return real_load(*args, **kwargs)

            def publish(model, **kwargs):
                observed.append(("publish", state.versions[0]))
                return real_publish(model, **kwargs)

            with patch.object(serve.model_loader, "load", side_effect=load), \
                    patch.object(state, "publish", side_effect=publish):
                job_id = state._start_index_job(force=True)
                state.index_thread.join(timeout=30)
            self.assertEqual(state.index_job(job_id)["state"], "completed")
            self.assertEqual([step for step, _ in observed], ["load", "publish"])
            self.assertTrue(all(model is initial for _, model in observed))
            self.assertIsNot(state.versions[0], initial)
            self.assertNotEqual(state.versions[0].snapshot_id, initial.snapshot_id)
            self.assertEqual(state.index_job(job_id)["snapshotId"], state.versions[0].snapshot_id)
            self.assertIs(state.versions[1], initial)

    def test_missing_dependency_marks_worker_failed(self):
        with TemporaryDirectory() as temporary:
            state = serve.State(SimpleNamespace(project=Path(temporary),
                task_cache=Path(temporary) / "jobs.sqlite"))
            with patch.object(state, "refresh", side_effect=ModuleNotFoundError("jsonschema")):
                job_id = state.start_initial_index()
                state.index_thread.join(timeout=3)
            self.assertFalse(state.index_thread.is_alive())
            self.assertFalse(state.busy)
            self.assertTrue(state.problem)
            self.assertEqual(state.index_job(job_id)["state"], "failed")
            self.assertIn("requirements.txt", state.index_job(job_id)["message"])

    def test_cancel_background_refresh_preserves_published_model(self):
        with TemporaryDirectory() as temporary:
            state = serve.State(SimpleNamespace(project=Path(temporary),
                task_cache=Path(temporary) / "jobs.sqlite"))
            published = SimpleNamespace(snapshot_id="published-snapshot")
            state.versions = (published,)
            state.stamp = {"old": 1}
            state.checked = 0
            entered = Event()

            def slow_load(_project, _profile, *, previous=None, cancel_event=None, **_kwargs):
                self.assertIs(previous, published)
                entered.set()
                if not cancel_event.wait(timeout=3):
                    raise TimeoutError("index cancellation was not requested")
                raise source_index.IndexCancelled("project indexing canceled")

            with patch.object(state, "signature", return_value={"changed": 2}), \
                    patch.object(serve.model_loader, "load", side_effect=slow_load):
                state.poll()
                self.assertTrue(entered.wait(timeout=2))
                job_id = state.index_job_id
                accepted = state.cancel_index_job(job_id)
                self.assertEqual(accepted["state"], "cancelling")
                state.index_thread.join(timeout=3)

            self.assertFalse(state.index_thread.is_alive())
            self.assertIs(state.versions[0], published)
            self.assertEqual(state.index_state, "canceled")
            self.assertFalse(state.problem)
            with self.assertRaises(source_index.Changed):
                state.cancel_index_job(job_id)

    def test_cancel_index_http_endpoint_requires_session_and_requests_stop(self):
        with TemporaryDirectory() as temporary:
            state = serve.State(SimpleNamespace(project=Path(temporary),
                task_cache=Path(temporary) / "jobs.sqlite"))
            state.busy = True
            state.index_job_id = "INDEXJOB-" + "A" * 32
            state.index_state = "running"
            state.index_cancel = Event()
            state.index_jobs[state.index_job_id] = {"jobId": state.index_job_id,
                "state": "running", "message": "indexing"}

            class Handler(serve.Handler):
                def log_message(self, *_args):
                    pass

            server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
            server.project, server.state = Path(temporary), state
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            self.addCleanup(server.server_close)
            self.addCleanup(server.shutdown)
            self.addCleanup(thread.join, 2)
            host = f"127.0.0.1:{server.server_port}"
            request = Request(f"http://{host}/api/v1/index/cancel", data=json.dumps(
                {"jobId": state.index_job_id}).encode(), method="POST", headers={
                    "Content-Type": "application/json", "Origin": "http://" + host,
                    "X-SAEL-Session": state.token, "X-SAEL-Confirm": "yes"})
            with urlopen(request, timeout=3) as response:
                self.assertEqual(response.status, 202)
                self.assertEqual(json.loads(response.read())["data"]["state"], "cancelling")
            self.assertTrue(state.index_cancel.is_set())
            status = Request(f"http://{host}/api/v1/index/jobs/{state.index_job_id}",
                headers={"X-SAEL-Session": state.token})
            with urlopen(status, timeout=3) as response:
                self.assertEqual(json.loads(response.read())["data"]["state"], "cancelling")


if __name__ == "__main__":
    unittest.main()
