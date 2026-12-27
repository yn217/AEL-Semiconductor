"""Read-only Git worktree identity (EXT-149 candidate). Never runs git or hooks."""
from pathlib import Path
import hashlib
import os
import re

_SHA = re.compile(r'[0-9a-f]{40}([0-9a-f]{24})?')


def _text(path, limit=4096):
    try:
        with open(path, encoding='utf8', errors='replace') as stream:
            return stream.read(limit).strip()
    except OSError:
        return None


def _resolve_head(common, git_dir):
    head = _text(git_dir / 'HEAD')
    if head is None:
        return None, None
    if _SHA.fullmatch(head):
        return None, head
    if not head.startswith('ref: '):
        return None, None
    ref = head[5:].strip()
    if (not ref.startswith('refs/') or '..' in ref.split('/')
            or '\\' in ref or ':' in ref or any(part in ('', '.') for part in ref.split('/'))):
        return ref, None
    for base in (git_dir, common):
        value = _text(base / ref)
        if value and _SHA.fullmatch(value):
            return ref, value
    # Stream packed refs: large repositories can exceed the old 1 MiB read cap.
    # Bound individual chunks so malformed lines cannot allocate unbounded memory.
    try:
        with open(common / 'packed-refs', encoding='utf8', errors='replace') as stream:
            continuation = False
            while chunk := stream.readline(4097):
                complete = chunk.endswith('\n')
                if not continuation and (complete or len(chunk) < 4097):
                    parts = chunk.rstrip('\r\n').split(' ', 1)
                    if len(parts) == 2 and parts[1] == ref and _SHA.fullmatch(parts[0]):
                        return ref, parts[0]
                continuation = not complete
    except OSError:
        pass
    return ref, None


def identify(project):
    """Return identity of the checkout at ``project`` or None when it is not Git-managed.

    kind: 'main' (own .git directory), 'linked' (worktree), 'unverified'
    (linked but the back-pointer or common dir does not agree). Equality of
    remote URLs is never used.
    """
    root = Path(project).resolve()
    marker = root / '.git'
    try:
        if marker.is_dir():
            git_dir = common = marker.resolve()
            kind, verified = 'main', True
        elif marker.is_file():
            first = (_text(marker) or '').splitlines()
            if not first or not first[0].startswith('gitdir:'):
                return None
            git_dir = Path(first[0][7:].strip())
            if not git_dir.is_absolute():
                git_dir = root / git_dir
            git_dir = git_dir.resolve()
            raw = _text(git_dir / 'commondir')
            common = (git_dir / raw).resolve() if raw else git_dir
            back = _text(git_dir / 'gitdir')
            back_path = Path(back) if back else None
            if back_path is not None and not back_path.is_absolute():
                back_path = git_dir / back_path
            verified = back_path is not None and os.path.normcase(str(back_path.resolve())) == os.path.normcase(str(marker))
            verified = verified and git_dir.parent.parent == common and git_dir.is_dir() and common.is_dir()
            kind = 'linked' if raw and verified else 'unverified'
        else:
            return None
    except OSError:
        return None
    branch, commit = _resolve_head(common, git_dir)
    return dict(root=str(root), commonDir=str(common), gitDir=str(git_dir), kind=kind,
                headRef=branch, headCommit=commit)


def cache_key(project):
    """Stable per-checkout key. Main checkouts and non-Git projects keep the legacy path key."""
    root = Path(project).resolve()
    identity = identify(root)
    material = os.fsencode(root)
    if identity and identity['kind'] != 'main':
        material += b'\0worktree\0' + os.fsencode(identity['commonDir']) + b'\0' + os.fsencode(identity['gitDir']) \
            + b'\0' + identity['kind'].encode()
    return hashlib.sha256(material).hexdigest()
