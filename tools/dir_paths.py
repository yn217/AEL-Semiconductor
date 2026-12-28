"""Common validation for repository-relative relocation paths."""
from pathlib import PurePosixPath, PureWindowsPath


def safe_path(path):
    if not isinstance(path, str) or not path or "\\" in path or ":" in path or chr(0) in path:
        return False
    p = PurePosixPath(path)
    return (bool(p.parts) and p.as_posix() == path and not p.is_absolute() and ".." not in p.parts
            and not any(PureWindowsPath(part).is_reserved() for part in p.parts))


def unique_moves(records):
    """Reject conflicting ledgers before a dict can silently overwrite a mapping."""
    sources, targets, moves = {}, {}, {}
    for old, new, phase in records:
        if not safe_path(old) or not safe_path(new):
            raise ValueError(f"unsafe relocation: {old!r} -> {new!r}")
        if old.casefold() in sources:
            raise ValueError(f"duplicate relocation source: {old}")
        if new.casefold() in targets:
            raise ValueError(f"relocation destination collision: {new}")
        sources[old.casefold()] = old
        targets[new.casefold()] = old
        moves[old] = (new, phase)
    for old, (new, _) in moves.items():
        if new != old and new.casefold() in sources:
            raise ValueError(f"relocation destination is another source: {old} -> {new}")
    return moves
