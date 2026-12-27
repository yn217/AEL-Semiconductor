"""Bounded, shared background lookups for expensive SV navigation indexes."""
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from threading import Lock


class DefinitionJobs:
    def __init__(self, workers=2, capacity=32):
        self.pool = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="sael-definition")
        self.capacity = capacity
        self.lock = Lock()
        self.jobs = OrderedDict()

    def lookup(self, key, compute):
        with self.lock:
            future = self.jobs.get(key)
            if future is None:
                if len(self.jobs) >= self.capacity:
                    expired = next((k for k, f in self.jobs.items() if f.done()), None)
                    if expired is None:
                        return "busy", None
                    del self.jobs[expired]
                future = self.pool.submit(compute)
                self.jobs[key] = future
            else:
                self.jobs.move_to_end(key)
            if not future.done():
                return "running", None
            try:
                return "ready", future.result()
            except Exception:
                # Permit a later explicit retry after a failed lookup.
                del self.jobs[key]
                raise

    def close(self):
        self.pool.shutdown(wait=True, cancel_futures=True)
