"""Pure checks for the docs/97 section 8.2 API/file contract (v0.24 review draft).

Limits are configuration candidates; unset limits are reported as "unknown".
"""
import hashlib
import os
import re
import secrets
import stat
from pathlib import Path, PureWindowsPath

CSP = "default-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'"
LOOPBACK_HOSTS = ("127.0.0.1", "localhost")


def host_origin_allowed(host, origin, port, *, write=False, navigation=False, fetch_site="none"):
    if host not in tuple(f"{name}:{port}" for name in LOOPBACK_HOSTS):
        return False
    if (write or origin) and origin != "http://" + host:
        return False
    return fetch_site in ("same-origin", "none") or navigation


def session_valid(presented, token):
    return bool(token) and secrets.compare_digest((presented or "").encode(), token.encode())


def redact_token(text, token):
    return text.replace(token, "[redacted]") if token and isinstance(text, str) else text


def contains_token(value, token):
    return bool(token) and token in repr(value)


def _is_link(st):
    return stat.S_ISLNK(st.st_mode) or bool(
        getattr(st, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400))


def check_relative_path(root, name):
    """Return the canonical path below root or raise ValueError."""
    if not isinstance(name, str) or not name or "\0" in name:
        raise ValueError("unsafe path")
    win = PureWindowsPath(name)
    if (win.anchor or win.drive or name.startswith(("\\\\", "//")) or ":" in name
            or ".." in win.parts or any(win.parts and PureWindowsPath(p).is_reserved() for p in win.parts)):
        raise ValueError("absolute, UNC, device or parent path forbidden")
    root = Path(root).resolve(strict=True)
    path = root
    for part in win.parts:
        path /= part
        try:
            st = path.lstat()
        except FileNotFoundError:
            continue
        if _is_link(st):
            raise ValueError("link or junction forbidden")
    canonical = path.resolve()
    root_text = os.path.normcase(str(root))
    canonical_text = os.path.normcase(str(canonical))
    if canonical_text != root_text and not canonical_text.startswith(root_text.rstrip(os.sep) + os.sep):
        raise ValueError("outside root")
    return canonical


def open_checked(root, name):
    """Open for reading, rejecting a file replaced between check and open."""
    path = check_relative_path(root, name)
    before = os.stat(path)
    handle = open(path, "rb")
    after = os.fstat(handle.fileno())
    if (after.st_dev, after.st_ino) != (before.st_dev, before.st_ino) or _is_link(os.lstat(path)):
        handle.close()
        raise ValueError("file replaced during check")
    return handle


def check_write(kind, allowed_kinds, expected_snapshot_id, current_snapshot_id,
                target_digest, current_digest):
    """Return (status, reason); status is ok, rejected, conflict or unknown."""
    if kind not in allowed_kinds:
        return "rejected", "kind not allowed"
    if not expected_snapshot_id or not target_digest:
        return "rejected", "expectedSnapshotId and targetDigest required"
    if current_snapshot_id is None or current_digest is None:
        return "unknown", "current state unavailable"
    if expected_snapshot_id != current_snapshot_id or target_digest != current_digest:
        return "conflict", "stale snapshot or digest"
    return "ok", ""


def digest_bytes(data):
    return "sha256:" + hashlib.sha256(data).hexdigest()


def check_limits(size, compressed_size, depth, limits):
    """limits: dict maxSize, maxRatio, maxDepth. Missing entries yield unknown."""
    ratio = (size / compressed_size) if compressed_size else None
    result = {}
    for key, value in (("maxSize", size), ("maxRatio", ratio), ("maxDepth", depth)):
        limit = (limits or {}).get(key)
        if limit is None:
            result[key] = "unknown"
        else:
            result[key] = "exceeded" if value is not None and value > limit else "ok"
    return result


def check_archive_member(dest, name):
    """Return the extraction target for an archive member inside dest, else ValueError."""
    return check_relative_path(dest, name)


_SQL_FORBIDDEN = re.compile(r"'|;|--|/\*")


def check_sql(sql, params):
    """Reject literals/stacked statements; placeholders must match params."""
    if _SQL_FORBIDDEN.search(sql):
        raise ValueError("literal or stacked SQL forbidden; use bind parameters")
    if sql.count("?") != len(params):
        raise ValueError("bind parameter count mismatch")


def check_external_args(argv, allowed):
    """allowed maps executable name to the set of permitted flags."""
    if not argv or argv[0] not in allowed:
        raise ValueError("executable not allowed")
    for arg in argv[1:]:
        if arg.startswith("-") and arg not in allowed[argv[0]]:
            raise ValueError("argument not allowed")
    return list(argv)
