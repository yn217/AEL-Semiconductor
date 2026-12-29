"""Bounded, cancellable elaboration jobs shared by the Workbench API."""
from collections import OrderedDict
import threading
import uuid
import subprocess

import elaborated_design
import elaboration
from source_index import Changed, IndexCancelled


class ElaborationJobs:
    def __init__(self, slot):
        self.slot = slot
        self.lock = threading.Lock()
        self.jobs = OrderedDict()

    def start(self, model, baseline=None):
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
                options = dict(cancel_event=event)
                if baseline is not None and elaboration.same_declared_profile(baseline, model):
                    options['baseline'] = baseline.elaboration_result
                result = elaboration.run(model, **options)
                with self.lock:
                    if event.is_set():
                        job['state'] = 'canceled'
                    else:
                        previous = baseline.elaboration_result if baseline is not None else None
                        if previous is not None:
                            try:
                                elaboration.require_same_record(previous, result)
                            except ValueError:
                                if elaboration.same_declared_profile(baseline, model):
                                    raise
                                # A new configuration can be published, but its
                                # hierarchy cannot be compared to this baseline.
                                previous = None
                                result.pop('_impact', None)
                        if previous is not None and baseline is not None and '_impact' in result:
                            result['_baselineSnapshotId'] = baseline.snapshot_id
                        outcome = elaborated_design.publish(previous, result)[1]
                        model.elaboration_publication = outcome
                        if outcome['published']:
                            model.elaboration_result = result
                            job['state'] = 'completed'
                        else:
                            job.update(state='failed', errorCode='not_publishable', message='公開条件を満たさないため、現行の展開結果は変わりません。',
                                       failedScopes=outcome['failedScopes'], unselected=outcome['unselected'],
                                       unselectedTotal=outcome['unselectedTotal'],
                                       unselectedTruncated=outcome['unselectedTruncated'],
                                       unresolved=outcome['unresolved'], unresolvedTotal=outcome['unresolvedTotal'],
                                       unresolvedTruncated=outcome['unresolvedTruncated'],
                                       configDigest=outcome['configDigest'], configParts=outcome['configParts'])
            except IndexCancelled:
                with self.lock:
                    job['state'] = 'canceled'
            except subprocess.TimeoutExpired:
                with self.lock:
                    job.update(state='failed', errorCode='timeout', message='展開時間の上限に達しました。')
            except Changed:
                with self.lock:
                    job.update(state='failed', errorCode='source_changed', message='原文が変更されました。版を再読み込みしてください。')
            except ValueError:
                with self.lock:
                    job.update(state='failed', errorCode='invalid_input', message='入力または展開上限を確認してください。')
            except Exception:
                with self.lock:
                    job.update(state='failed', errorCode='worker_failed', message='展開処理に失敗しました。')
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
        with self.lock:
            job = self.jobs.get(job_id)
            if not job or job['snapshotId'] != snapshot_id:
                raise Changed('Elaboration job is unavailable')
            if cancel and job['state'] in ('queued', 'running'):
                job['_cancel'].set()
            return self.public(job)
