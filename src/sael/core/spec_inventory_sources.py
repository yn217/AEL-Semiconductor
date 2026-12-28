"""Bounded, read-only source access and content-addressed inventory preservation."""
import hashlib
import os
from pathlib import Path
import tempfile

from sael.integration.security_confidentiality import open_checked, check_relative_path
from sael.source.source_index import IndexCancelled, version


class SourceChanged(ValueError):
    pass


def checked_hash(root, rel, limit, cancel_event=None, output=None):
    """Hash a verified file handle, optionally copying it to a private staging file."""
    with open_checked(root, rel) as source:
        before = os.fstat(source.fileno())
        if before.st_size > limit:
            raise ValueError("LIMIT_EXCEEDED")
        digest, count = hashlib.sha256(), 0
        while chunk := source.read(1024 * 1024):
            if cancel_event is not None and cancel_event.is_set():
                raise IndexCancelled("inventory cancelled")
            count += len(chunk)
            if count > limit:
                raise ValueError("LIMIT_EXCEEDED")
            digest.update(chunk)
            if output is not None:
                output.write(chunk)
        if version(before) != version(os.fstat(source.fileno())):
            raise SourceChanged("CHANGED_DURING_READ")
    # Check the pathname again to catch replacement while the old handle was open.
    with open_checked(root, rel) as current:
        if version(before) != version(os.fstat(current.fileno())):
            raise SourceChanged("CHANGED_DURING_READ")
    return digest.hexdigest(), before.st_size


def pin_source(root, rel, expected, ledger_dir, limit, cancel_event=None):
    """Preserve exact bytes by digest before parsing. Never write to the original."""
    ledger_dir = Path(ledger_dir)
    if len(expected) != 64 or any(c not in "0123456789abcdef" for c in expected):
        raise ValueError("invalid source digest")
    originals = ledger_dir / "originals"
    # Reject links in the archive directory, including an existing digest file.
    check_relative_path(ledger_dir, "originals")
    originals.mkdir(parents=True, exist_ok=True)
    check_relative_path(ledger_dir, "originals/" + expected)
    target = originals / expected
    if target.exists():
        current, size = checked_hash(root, rel, limit, cancel_event)
        if current != expected:
            raise SourceChanged("CHANGED_DURING_READ")
        existing, _ = checked_hash(ledger_dir, "originals/" + expected, limit, cancel_event)
        if existing != expected:
            raise ValueError("ARCHIVE_HASH_MISMATCH")
        return target, size
    temp = None
    try:
        with tempfile.NamedTemporaryFile(dir=originals, prefix=".stage-", delete=False) as staged:
            temp = Path(staged.name)
            actual, size = checked_hash(root, rel, limit, cancel_event, staged)
            staged.flush()
            os.fsync(staged.fileno())
        if actual != expected:
            raise SourceChanged("CHANGED_DURING_READ")
        os.replace(temp, target)
        return target, size
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)
