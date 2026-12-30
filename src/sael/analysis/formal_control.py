"""Cancellation for interactive formal runs within the local server process."""
from contextlib import contextmanager
from contextvars import ContextVar
from threading import Event, Lock


class FormalCanceled(RuntimeError):
    pass


_active = {}
_lock = Lock()
_current = ContextVar("formal_cancel_event", default=None)


@contextmanager
def formal_run_scope(key):
    event = Event()
    with _lock:
        if key in _active:
            raise ValueError("Formal run already active")
        _active[key] = event
    token = _current.set(event)
    try:
        yield
    finally:
        _current.reset(token)
        with _lock:
            _active.pop(key, None)


def request_formal_cancel(key):
    with _lock:
        event = _active.get(key)
        if event is None:
            return False
        event.set()
        return True


def check_formal_cancel():
    event = _current.get()
    if event is not None and event.is_set():
        raise FormalCanceled("Formal run canceled")
