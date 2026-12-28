"""Read-only specification previews before the project index is available."""
import codecs
import base64
import hashlib
from itertools import chain
import json
import os
import sqlite3
from functools import lru_cache
from fnmatch import fnmatch
from concurrent.futures import Future
from bisect import bisect_left
from collections import OrderedDict
from pathlib import Path
from threading import Lock

from model_loader import read_object, safe_path, validate
from source_index import Changed, version

WINDOW = 64 * 1024
EXTENSIONS = {".md", ".markdown"}
RTL_EXTENSIONS = {".sv", ".svh", ".v", ".vh"}

# Cache directory listings across cursor pages. Directory metadata invalidates
# entries after additions, removals and renames. Oversized directories use
# temporary disk indexes instead of retaining unbounded name lists.
_directory_cache = OrderedDict()
_directory_builds = {}
_directory_lock = Lock()
_directory_name_limit = 200_000
_directory_entry_limit = 64
_directory_disk_limit = 4
_directory_weight = 0


@lru_cache(maxsize=32)
def _preview_config(path, stamp):
    # Cache only validated configuration for this exact file version. Preview
    # requests must not initialize the full indexing model on every page.
    config = read_object(path)
    if version(path.stat()) != stamp:
        raise Changed
    validate(config, project=True)
    return config


class PreviewProject:
    def __init__(self, project, profile=None):
        self.root = Path(project).resolve()
        path = safe_path(self.root, 'sael.project.yaml')
        self.config = _preview_config(path, version(path.stat()))
        profiles = {p['id']: p for p in self.config['profiles']}
        self.profile = profile or self.config['defaultProfile']
        if len(profiles) != len(self.config['profiles']):
            raise ValueError('ID-001: duplicate profile')
        if self.profile not in profiles or self.config['defaultProfile'] not in profiles:
            raise ValueError('REF-001: unknown profile')

    def ignored(self, path):
        rel = path.relative_to(self.root).as_posix()
        return any(fnmatch(rel, p) or fnmatch(rel + '/', p) for p in self.config['ignore'])


class DiskDirectoryListing:
    """Ordered directory entries in a temporary database for very wide folders."""
    def __init__(self, entries, remaining):
        self._lock = Lock()
        self._db = sqlite3.connect("", check_same_thread=False)
        try:
            self._db.execute("CREATE TABLE entries (name BLOB PRIMARY KEY, directory INTEGER NOT NULL) WITHOUT ROWID")
            encode = lambda name: name.encode("utf8", "surrogatepass")
            self._db.executemany("INSERT INTO entries VALUES (?, ?)", ((encode(n), d) for n, d in entries))
            batch = []
            for entry in remaining:
                if not entry.is_symlink():
                    batch.append((encode(entry.name), entry.is_dir(follow_symlinks=False)))
                if len(batch) >= 2048:
                    self._db.executemany("INSERT INTO entries VALUES (?, ?)", batch)
                    batch.clear()
            self._db.executemany("INSERT INTO entries VALUES (?, ?)", batch)
            self._db.commit()
        except BaseException:
            self._db.close()
            raise

    def from_name(self, lower):
        inclusive = True
        while True:
            with self._lock:
                if lower is None:
                    rows = self._db.execute("SELECT name, directory FROM entries ORDER BY name LIMIT 2048").fetchall()
                else:
                    operator = ">=" if inclusive else ">"
                    rows = self._db.execute(
                        f"SELECT name, directory FROM entries WHERE name {operator} ? ORDER BY name LIMIT 2048",
                        (lower.encode("utf8", "surrogatepass"),)).fetchall()
            if not rows:
                return
            for name, directory in rows:
                yield name.decode("utf8", "surrogatepass"), directory
            lower, inclusive = rows[-1][0].decode("utf8", "surrogatepass"), False

    def __del__(self):
        db = getattr(self, "_db", None)
        if db is not None:
            db.close()


def _listing_weight(listing):
    return 0 if isinstance(listing, DiskDirectoryListing) else len(listing or ())


def _directory_listing(directory):
    global _directory_weight
    stamp = lambda stat: (stat.st_dev, stat.st_ino, stat.st_mtime_ns, stat.st_ctime_ns)
    before = stamp(directory.stat())
    key = (directory, before)
    with _directory_lock:
        cached = _directory_cache.get(directory)
        if cached and cached[0] == before:
            _directory_cache.move_to_end(directory)
            return cached[1]
        pending = _directory_builds.get(key)
        owner = pending is None
        if owner:
            pending = _directory_builds[key] = Future()
    if not owner:
        return pending.result()
    try:
        listing = _build_directory_listing(directory)
        unchanged = stamp(directory.stat()) == before
        if unchanged:
            with _directory_lock:
                old = _directory_cache.pop(directory, None)
                if old:
                    _directory_weight -= _listing_weight(old[1])
                _directory_cache[directory] = (before, listing)
                _directory_weight += _listing_weight(listing)
                disk_keys = [path for path, (_, value) in _directory_cache.items()
                             if isinstance(value, DiskDirectoryListing)]
                for path in disk_keys[:-_directory_disk_limit]:
                    del _directory_cache[path]
                while len(_directory_cache) > _directory_entry_limit or _directory_weight > _directory_name_limit:
                    _, (_, removed) = _directory_cache.popitem(last=False)
                    _directory_weight -= _listing_weight(removed)
        pending.set_result(listing)
        return listing
    except BaseException as exc:
        pending.set_exception(exc)
        raise
    finally:
        with _directory_lock:
            _directory_builds.pop(key, None)


def _build_directory_listing(directory):
    names = []
    with os.scandir(directory) as entries:
        for entry in entries:
            if len(names) >= _directory_name_limit:
                return DiskDirectoryListing(names, chain((entry,), entries))
            if not entry.is_symlink():
                names.append((entry.name, entry.is_dir(follow_symlinks=False)))
    return tuple(sorted(names))


def path_page(project, profile=None, *, kind="spec", query="", cursor=None, limit=200, budget=2000):
    """Resume a bounded, ordered directory scan without walking completed branches."""
    model = PreviewProject(project, profile)
    if (kind not in {"spec", "rtl"} or not isinstance(query, str) or len(query) > 200
            or "\0" in query or not 1 <= limit <= 200 or not 1 <= budget <= 20000):
        raise ValueError("Invalid preview search")
    query = query.strip().casefold()
    configured = list(dict.fromkeys(safe_path(model.root, p) for p in model.config["roots"]["specs" if kind == "spec" else "rtl"]))
    roots = [p for p in configured if not any(p != other and p.is_relative_to(other)
             and other.is_dir() for other in configured)]
    scope = hashlib.sha256(repr((str(model.root), model.profile, kind, query, roots,
                                 model.config['ignore'])).encode()).hexdigest()
    root_index, marker = 0, ()
    if cursor:
        try:
            if len(cursor) > 8192:
                raise ValueError
            bound, root_index, parts = json.loads(base64.urlsafe_b64decode(cursor.encode()).decode())
            if (bound != scope or type(root_index) is not int or not 0 <= root_index < len(roots)
                    or not isinstance(parts, list) or not parts or any(not isinstance(p, str) or
                    p in {"", ".", ".."} or "/" in p or "\\" in p or "\0" in p for p in parts)):
                raise ValueError
            marker = tuple(parts)
        except (ValueError, TypeError, UnicodeError) as exc:
            raise ValueError("Invalid preview cursor") from exc

    def token(index, parts):
        return base64.urlsafe_b64encode(json.dumps([scope, index, parts]).encode()).decode()

    extensions = EXTENSIONS if kind == "spec" else RTL_EXTENSIONS
    items, visited, last = [], 0, None
    for index in range(root_index, len(roots)):
        base = roots[index]
        after = marker if index == root_index else ()
        base_file = base.is_file()
        if base_file:
            entries = [iter([(base, (base.name,), False)])]
        else:
            def children(directory, prefix):
                lower = after[len(prefix)] if len(prefix) < len(after) and prefix == after[:len(prefix)] else None
                try:
                    listing = _directory_listing(directory)
                except (FileNotFoundError, NotADirectoryError, PermissionError):
                    return
                if isinstance(listing, DiskDirectoryListing):
                    for name, is_directory in listing.from_name(lower):
                        yield directory / name, prefix + (name,), bool(is_directory)
                    return
                if listing is not None:
                    start = bisect_left(listing, (lower, False)) if lower is not None else 0
                    for position in range(start, len(listing)):
                        name, is_directory = listing[position]
                        yield directory / name, prefix + (name,), is_directory
                    return
            entries = [children(base, ())]
        while entries:
            try:
                path, parts, directory = next(entries[-1])
            except StopIteration:
                entries.pop()
                continue
            if parts <= after and (not directory or after[:len(parts)] != parts):
                continue
            if parts > after:
                # Excluded and inaccessible entries still cost traversal work.
                # Advance the cursor before filtering so a folder containing
                # only excluded files cannot bypass the per-request budget.
                visited += 1
                last = parts
            if model.ignored(path):
                if visited >= budget:
                    return dict(items=items, nextCursor=token(index, last), truncated=True)
                continue
            if parts <= after:
                # Re-enter the cursor's ancestors without charging the scan budget.
                try:
                    safe_path(model.root, path.relative_to(model.root).as_posix())
                except ValueError:
                    continue
            else:
                relative = path.relative_to(model.root).as_posix()
                matches = not directory and path.suffix.lower() in extensions and query in relative.casefold()
                # scandir supplies names from a validated parent. Resolve only
                # directories and matching files before entering or exposing them.
                if directory or matches:
                    try:
                        safe_path(model.root, relative)
                    except ValueError:
                        if visited >= budget:
                            return dict(items=items, nextCursor=token(index, last), truncated=True)
                        continue
                if matches and path.is_file():
                    if relative not in items:
                        items.append(relative)
                if len(items) >= limit or visited >= budget:
                    return dict(items=items, nextCursor=token(index, last), truncated=True)
            if directory:
                entries.append(children(path, parts))
        marker = ()
    return dict(items=items, nextCursor=None, truncated=False)


def indexed_position(source, offset, preview_version):
    """Resolve a preview byte position against the same indexed file version."""
    # Registered artifacts use the indexed content hash; previews use a stamp token.
    # Both are bound to this source, whose reader checks the stamp.
    if preview_version not in (source.hash, hashlib.sha256(repr(source.stamp).encode()).hexdigest()):
        raise Changed
    if type(offset) is not int or not 0 <= offset <= source.stamp[2]:
        raise ValueError("Invalid preview offset")
    line, column = source.coordinate_at_byte(offset)
    return (line, column) if line <= source.lines else (source.lines, 1)


def indexed_line(source, offset, preview_version):
    return indexed_position(source, offset, preview_version)[0]


def spec_paths(project, profile=None, limit=200, *, kind="spec", query=""):
    model = PreviewProject(project, profile)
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
    model = PreviewProject(project, profile)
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
