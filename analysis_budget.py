"""FIFO admission control for memory-intensive syntax analysis."""
from collections import deque
from contextlib import contextmanager
from threading import Condition


class AnalysisBudget:
    def __init__(self, max_bytes, max_jobs):
        if max_bytes < 1 or max_jobs < 1:
            raise ValueError('invalid analysis budget')
        self.max_bytes, self.max_jobs = max_bytes, max_jobs
        self._condition = Condition()
        self._waiting = deque()
        self._bytes = self._jobs = 0

    @contextmanager
    def reserve(self, size, cancel=None):
        if not isinstance(size, int) or not 0 <= size <= self.max_bytes:
            raise ValueError('analysis input exceeds budget')
        ticket = object()
        with self._condition:
            def check_cancel():
                if cancel is not None and cancel.is_set():
                    from source_index import IndexCancelled
                    raise IndexCancelled('SV analysis canceled')
            check_cancel()
            self._waiting.append(ticket)
            self._condition.notify_all()
            try:
                while True:
                    check_cancel()
                    if (self._waiting[0] is ticket and self._jobs < self.max_jobs
                            and self._bytes + size <= self.max_bytes):
                        break
                    self._condition.wait(0.05 if cancel is not None else None)
            except BaseException:
                self._waiting.remove(ticket)
                self._condition.notify_all()
                raise
            self._waiting.popleft()
            self._jobs += 1
            self._bytes += size
            self._condition.notify_all()
        try:
            yield
        finally:
            with self._condition:
                self._jobs -= 1
                self._bytes -= size
                self._condition.notify_all()


# Input-byte admission limits, not a bound on native parser RSS.
SV_PARSE_BUDGET = AnalysisBudget(64 * 1024**2, 2)
