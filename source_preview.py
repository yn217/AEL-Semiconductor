"""Read-only specification previews before the project index is available."""
import codecs
import hashlib
import os
from pathlib import Path

from model_loader import Model, safe_path
from source_index import Changed, version

WINDOW = 64 * 1024
EXTENSIONS = {".md", ".markdown"}
RTL_EXTENSIONS = {".sv", ".svh", ".v", ".vh"}


def indexed_line(source, offset, preview_version):
    """Resolve a preview byte position against the same indexed file version."""
    if hashlib.sha256(repr(source.stamp).encode()).hexdigest() != preview_version:
        raise Changed
    if type(offset) is not int or not 0 <= offset <= source.stamp[2]:
        raise ValueError("Invalid preview offset")
    line, _ = source.coordinate_at_byte(offset)
    return min(line, source.lines)


def spec_paths(project, profile=None, limit=200, *, kind="spec", query=""):
    model = Model(project, profile, False)
    if kind not in {"spec", "rtl"}:
        raise ValueError("Invalid preview kind")
    if not isinstance(query, str) or len(query) > 200 or "\0" in query:
        raise ValueError("Invalid preview search")
    query = query.strip().casefold()
    extensions = EXTENSIONS if kind == "spec" else RTL_EXTENSIONS
    found = []
    visited = 0
    for root in model.config["roots"]["specs" if kind == "spec" else "rtl"]:
        base = safe_path(model.root, root)
        if base.is_file():
            relative = base.relative_to(model.root).as_posix()
            if (base.suffix.lower() in extensions and not model.ignored(base)
                    and query in relative.casefold() and relative not in found):
                if len(found) >= limit:
                    return dict(items=found, truncated=True)
                found.append(relative)
            continue
        for directory, dirs, files in os.walk(base, followlinks=False):
            visited += 1
            if visited > 2000:
                return dict(items=found, truncated=True, scanLimited=True)
            parent = Path(directory)
            safe_dirs = []
            for name in sorted(dirs):
                path = parent / name
                if model.ignored(path):
                    continue
                try:
                    safe_path(model.root, path.relative_to(model.root).as_posix())
                except ValueError:
                    continue
                safe_dirs.append(name)
            dirs[:] = safe_dirs
            for name in sorted(files):
                path = parent / name
                if path.suffix.lower() not in extensions or model.ignored(path):
                    continue
                relative = path.relative_to(model.root).as_posix()
                if query not in relative.casefold():
                    continue
                try:
                    safe_path(model.root, relative)
                except ValueError:
                    continue
                if relative not in found:
                    if len(found) >= limit:
                        return dict(items=found, truncated=True)
                    found.append(relative)
    return dict(items=found, truncated=False)


def read_spec(project, profile, relative, offset, expected_version=None, *, kind="spec"):
    model = Model(project, profile, False)
    if kind not in {"spec", "rtl"}:
        raise ValueError("Invalid preview kind")
    extensions = EXTENSIONS if kind == "spec" else RTL_EXTENSIONS
    path = safe_path(model.root, relative)
    roots = [safe_path(model.root, p) for p in model.config["roots"]["specs" if kind == "spec" else "rtl"]]
    if (path.suffix.lower() not in extensions or model.ignored(path) or not path.is_file()
            or not any(path.is_relative_to(root) for root in roots)
            or type(offset) is not int or offset < 0):
        raise ValueError("Invalid specification preview")
    with path.open("rb") as stream:
        stamp = version(os.fstat(stream.fileno()))
        token = hashlib.sha256(repr(stamp).encode()).hexdigest()
        if (offset and not expected_version) or (expected_version and expected_version != token):
            raise Changed
        if offset > stamp[2]:
            raise ValueError("Invalid preview offset")
        stream.seek(offset)
        raw = stream.read(WINDOW)
        decoder = codecs.getincrementaldecoder("utf8")()
        text = decoder.decode(raw, final=offset + len(raw) == stamp[2])
        pending = len(decoder.getstate()[0])
        next_offset = offset + len(raw) - pending
        if version(os.fstat(stream.fileno())) != stamp or version(path.stat()) != stamp:
            raise Changed
    return dict(text=text, offset=offset, version=token,
                next=next_offset if next_offset < stamp[2] else None)
