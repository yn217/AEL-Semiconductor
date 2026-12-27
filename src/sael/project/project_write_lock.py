"""Nonblocking, process-scoped advisory locks for project publication."""
from contextlib import contextmanager
import os

from source_index import Changed, cache_dir


class WriteBusy(Changed):
    """Another process is publishing to the same project."""


@contextmanager
def publication_lock(project):
    with project_lock(project, "publication.lock"):
        yield


@contextmanager
def project_lock(project, name):
    # Keep the lock file stable. Unlinking it could split concurrent locks
    # across different inodes. The OS releases the lock on process exit.
    if name not in ("publication.lock", "inventory.lock"):
        raise ValueError("unknown project lock")
    path = cache_dir(project) / name
    with path.open("a+b") as stream:
        stream.seek(0)
        if os.name == "nt":
            import msvcrt
            try:
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError as exc:
                raise WriteBusy("Project publication is busy; retry after reloading") from exc
            try:
                yield
            finally:
                stream.seek(0)
                msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            try:
                fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise WriteBusy("Project publication is busy; retry after reloading") from exc
            try:
                yield
            finally:
                fcntl.flock(stream.fileno(), fcntl.LOCK_UN)
