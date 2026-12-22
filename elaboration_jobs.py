"""Bounded, cancellable elaboration jobs shared by the Workbench API."""
from collections import OrderedDict
import threading
import uuid

import elaboration
from source_index import IndexCancelled


class ElaborationJobs:
    def __init__(self, slot):
        self.slot = slot
        self.lock = threading.Lock()
        self.jobs = OrderedDict()

    def start(self, model):
        with self.lock:
            for job in self.jobs.values():
                if job['snapshotId'] == model.snapshot_id and job['state'] in ('queued', 'running'):
                    return self.public(job)
            if getattr(model, 'elaboration_result', None) is not None:
                return dict(snapshotId=model.snapshot_id, state='completed')
            if not self.slot.acquire(blocking=False):
                raise RuntimeError('Elaboration is busy')
            job_id = 'ELAB-' + uuid.uuid4().hex.upper()
            event = threading.Event()
            job = dict(jobId=job_id, snapshotId=model.snapshot_id, state='queued', _cancel=event)
            self.jobs[job_id] = job
            while len(self.jobs) > 16:
                self.jobs.popitem(last=False)

        def work():
            try:
                with self.lock:
                    job['state'] = 'running'
                result = elaboration.run(model, cancel_event=event)
                with self.lock:
                    if event.is_set():
                        job['state'] = 'canceled'
                    else:
                        model.elaboration_result = result
                        job['state'] = 'completed'
            except IndexCancelled:
                with self.lock:
                    job['state'] = 'canceled'
            except Exception as exc:
                with self.lock:
                    job.update(state='failed', message=type(exc).__name__)
            finally:
                self.slot.release()

        try:
            threading.Thread(target=work, name='sael-elaboration', daemon=True).start()
        except RuntimeError:
            with self.lock:
                self.jobs.pop(job_id, None)
            self.slot.release()
            raise
        with self.lock:
            return self.public(job)

    @staticmethod
    def public(job):
        return {key: value for key, value in job.items() if not key.startswith('_')}

    def get(self, job_id, snapshot_id, cancel=False):
        from source_index import Changed
        with self.lock:
            job = self.jobs.get(job_id)
            if not job or job['snapshotId'] != snapshot_id:
                raise Changed('Elaboration job is unavailable')
            if cancel and job['state'] in ('queued', 'running'):
                job['_cancel'].set()
            return self.public(job)
