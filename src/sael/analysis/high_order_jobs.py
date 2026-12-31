"""Bounded local workers for resumable high-order registration."""
from collections import OrderedDict
from copy import deepcopy
from pathlib import Path
import threading
import uuid

from . import high_order_frontier as frontier


class HighOrderJobs:
    def __init__(self, capacity=4, history=32):
        if type(capacity) is not int or capacity < 1 or type(history) is not int or history < capacity:
            raise ValueError('Invalid job capacity')
        self.capacity, self.history = capacity, history
        self.lock = threading.Lock()
        self.jobs = OrderedDict()

    def start(self, model, record, *, expected_next, budget, catalog_digest=None):
        record = deepcopy(record)
        root = str(Path(model.root).resolve())
        scope = frontier._scope(model, record, catalog_digest)
        with self.lock:
            active = [j for j in self.jobs.values() if j['state'] == 'RUNNING']
            if len(active) >= self.capacity or any(j['root'] == root and j['scope'] == scope for j in active):
                raise ValueError('Exploration worker capacity or scope already active')
            while len(self.jobs) >= self.history:
                old = next(k for k, j in self.jobs.items() if j['state'] != 'RUNNING')
                del self.jobs[old]
            jid = 'HJOB-' + uuid.uuid4().hex
            job = dict(root=root, snapshot=model.snapshot_id, scope=scope, state='RUNNING',
                       cancel=threading.Event(), next=str(expected_next), result=None, error=None)
            self.jobs[jid] = job

        def work():
            cursor = expected_next
            try:
                while not job['cancel'].is_set():
                    result = frontier.advance(model, record, expected_next=cursor, budget=budget,
                                              catalog_digest=catalog_digest)
                    cursor = int(result['next'])
                    with self.lock:
                        job.update(next=str(cursor), result=result)
                    if result['state'] != 'partial':
                        break
                with self.lock:
                    job['state'] = 'CANCELLED' if job['cancel'].is_set() else 'STOPPED' if (
                        job['result'] and job['result']['state'] == 'budget_stopped') else 'COMPLETED'
            except Exception as exc:
                with self.lock:
                    job.update(state='FAILED', error=type(exc).__name__)

        threading.Thread(target=work, name='sael-high-order', daemon=True).start()
        return jid

    def status(self, jid, model, *, cancel=False):
        root = str(Path(model.root).resolve())
        with self.lock:
            job = self.jobs.get(jid)
            if not job or job['root'] != root or job['snapshot'] != model.snapshot_id:
                raise KeyError('Unknown exploration job')
            if cancel and job['state'] == 'RUNNING':
                job['cancel'].set()
            return dict(jobId=jid, scopeDigest=job['scope'], state=job['state'], next=job['next'],
                        cancelRequested=job['cancel'].is_set(), result=job['result'], error=job['error'])
