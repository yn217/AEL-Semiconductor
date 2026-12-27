"""EXT-137 candidate scope manifest. Reads only explicitly named inputs."""
from pathlib import Path
from sael.core.ai_change_gate import _safe_rel, _file_digest


def scope_manifest(root, targets, required, excluded):
    root = Path(root).resolve()
    if not targets or not isinstance(targets, list) or not isinstance(required, list) or not isinstance(excluded, list):
        raise ValueError("Explicit target, required and excluded lists are needed")
    if set(targets + required) & set(excluded):
        raise ValueError("Excluded paths overlap the requested scope")
    files = {}
    for rel in sorted(set(targets + required)):
        path = _safe_rel(root, rel)
        if not path.is_file() or any(p.is_symlink() for p in (root / rel, *(root / rel).parents) if p != root):
            raise ValueError("Input is not a regular unlinked file: " + rel)
        files[rel] = _file_digest(path)
    for rel in excluded:
        _safe_rel(root, rel)
    return dict(targets=list(targets), required=list(required), excluded=list(excluded),
                inputDigests=files, review="candidate")
