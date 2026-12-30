"""Private, content-verified copies of explicitly pinned source files."""
from collections import OrderedDict
from concurrent.futures import Future, TimeoutError as FutureTimeout
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
from threading import BoundedSemaphore, Lock

import source_index

ARTIFACT = re.compile(r"[A-Z][A-Z0-9_-]{0,127}\Z")
HASH = re.compile(r"[a-f0-9]{64}\Z")
ARCHIVE_INDEX_BYTES = 64 * source_index.LIMIT
ARCHIVE_INDEX_COUNT = 8


class SourceArchive:
    def __init__(self, project):
        self.root = source_index.cache_dir(Path(project)) / "pinned-sources"
        self._lock = Lock()
        self._copies = BoundedSemaphore(2)
        self._verifications = BoundedSemaphore(2)
        self._loading = {}
        self._pinning = {}
        self._cache = OrderedDict()
        self._cache_bytes = 0

    def path(self, artifact, digest):
        if not isinstance(artifact, str) or not ARTIFACT.fullmatch(artifact) or not isinstance(digest, str) or not HASH.fullmatch(digest):
            raise ValueError("Invalid pinned source identity")
        return self.root / (artifact + "-" + digest + ".source")

    def _remember(self, artifact, digest, source):
        weight = source_index.indexed_weight(source)
        with self._lock:
            key = artifact, digest
            previous = self._cache.pop(key, None)
            if previous is not None:
                self._cache_bytes -= previous[1]
            if weight > ARCHIVE_INDEX_BYTES:
                return source
            self._cache[key] = source, weight
            self._cache_bytes += weight
            self._cache.move_to_end(key)
            while len(self._cache) > ARCHIVE_INDEX_COUNT or self._cache_bytes > ARCHIVE_INDEX_BYTES:
                _, (_, removed) = self._cache.popitem(last=False)
                self._cache_bytes -= removed
        return source

    def _write_index(self, source):
        data = source.pack_index()
        header = json.dumps(dict(format=3, hash=source.hash, lfHash=source.lf_hash, lines=source.lines,
                                 stamp=source.stamp), separators=(",", ":")).encode()
        checksum = hashlib.sha256(header + data).digest()
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(dir=self.root, prefix=".index-", delete=False) as out:
                temporary = Path(out.name)
                out.write(len(header).to_bytes(4, "big") + header + checksum)
                out.write(data)
                out.flush()
                os.fsync(out.fileno())
            os.replace(temporary, source.path.with_suffix(".idx"))
            temporary = None
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)

    def _read_index(self, path, stamp, digest):
        try:
            with path.with_suffix(".idx").open("rb") as stream:
                size = int.from_bytes(stream.read(4), "big")
                if not 1 <= size <= 4096:
                    return None
                header, checksum = stream.read(size), stream.read(32)
                meta = json.loads(header)
                lines = meta["lines"]
                if (meta.get("format") != 3 or meta["hash"] != digest or tuple(meta["stamp"]) != stamp
                        or not isinstance(lines, int) or not 1 <= lines <= stamp[2] + 1):
                    return None
                length = source_index.index_size(lines, stamp[2])
                data = stream.read(length + 1)
                if len(data) != length or hashlib.sha256(header + data).digest() != checksum:
                    return None
            source = source_index.Source.__new__(source_index.Source)
            source._init_caches()
            source.path, source.stamp, source.lines = path, stamp, lines
            source.hash, source.lf_hash = digest, meta["lfHash"]
            source.unpack_index(data)
            return source
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def pin(self, artifact, source, cancel_event=None):
        # Multiple tabs may pin the same large file at once. Share the copy
        # and verification, including failures, for this exact content identity.
        self.path(artifact, source.hash)
        key = artifact, source.hash
        def check_cancelled():
            if cancel_event is not None and cancel_event.is_set():
                raise source_index.IndexCancelled("source archive copy canceled")

        while True:
            check_cancelled()
            with self._lock:
                pending = self._pinning.get(key)
                owner = pending is None
                if owner:
                    pending = self._pinning[key] = Future()
            if owner:
                break
            try:
                while True:
                    check_cancelled()
                    try:
                        result = pending.result(timeout=0.05)
                        check_cancelled()
                        return result
                    except FutureTimeout:
                        if pending.done():
                            raise
                        continue
            except source_index.IndexCancelled:
                check_cancelled()
                # The owner canceled its copy. Wait for its cleanup before
                # retrying so an independent caller can still pin the source.
                with self._lock:
                    if self._pinning.get(key) is pending:
                        self._pinning.pop(key, None)
        try:
            result = (self._pin(artifact, source, cancel_event) if cancel_event is not None
                      else self._pin(artifact, source))
            check_cancelled()
            self._write_lf_reference(artifact, source)
            pending.set_result(result)
            return result
        except BaseException as exc:
            pending.set_exception(exc)
            raise
        finally:
            with self._lock:
                if self._pinning.get(key) is pending:
                    self._pinning.pop(key, None)

    def _write_lf_reference(self, artifact, source):
        """Persist the normalized identity for anchors created from Git LF."""
        path = self.path(artifact, source.lf_hash).with_suffix(".lfref")
        # Repeated link creation usually pins the same content. Avoid a
        # durable write when the reference already identifies these bytes.
        try:
            with path.open("rb") as existing:
                if existing.read(65) == source.hash.encode("ascii"):
                    return
        except FileNotFoundError:
            pass
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(dir=self.root, prefix=".lfref-", delete=False) as out:
                temporary = Path(out.name)
                out.write(source.hash.encode("ascii"))
                out.flush()
                os.fsync(out.fileno())
            os.replace(temporary, path)
            temporary = None
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)

    def get_normalized(self, artifact, digest):
        """Resolve an LF identity through a verified archived source."""
        exact = self.get(artifact, digest)
        if exact is not None:
            return exact
        path = self.path(artifact, digest).with_suffix(".lfref")
        try:
            with path.open("rb") as stream:
                raw = stream.read(65)
            target = raw.decode("ascii")
            if not HASH.fullmatch(target):
                return None
            source = self.get(artifact, target)
            return source if source and source.lf_hash == digest else None
        except (FileNotFoundError, UnicodeError):
            return None

    def _pin(self, artifact, source, cancel_event=None):
        def check_cancelled():
            if cancel_event is not None and cancel_event.is_set():
                raise source_index.IndexCancelled("source archive copy canceled")

        check_cancelled()
        destination = self.path(artifact, source.hash)
        if self.get(artifact, source.hash) is not None:
            return
        if not self._copies.acquire(blocking=False):
            raise RuntimeError("Too many source copies in progress")
        temporary = None
        try:
            self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
            digest = hashlib.sha256()
            with source.path.open("rb") as original, tempfile.NamedTemporaryFile(
                    dir=self.root, prefix=".copy-", delete=False) as out:
                temporary = Path(out.name)
                source.check(original)
                while chunk := original.read(source_index.LIMIT):
                    check_cancelled()
                    digest.update(chunk)
                    out.write(chunk)
                source.check(original)
                check_cancelled()
                out.flush()
                os.fsync(out.fileno())
            if digest.hexdigest() != source.hash:
                raise source_index.Changed
            check_cancelled()
            os.replace(temporary, destination)
            temporary = None
            copy = source_index.Source.__new__(source_index.Source)
            copy._init_caches()
            copy.path, copy.stamp = destination, source_index.version(destination.stat())
            copy.hash, copy.lf_hash = source.hash, source.lf_hash
            copy.lines, copy.offsets = source.lines, source.offsets
            copy._checkpoints = source._checkpoints
            self._write_index(copy)
            self._remember(artifact, source.hash, copy)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
            self._copies.release()

    def get(self, artifact, digest):
        path = self.path(artifact, digest)
        try:
            stamp = source_index.version(path.stat())
        except FileNotFoundError:
            return None
        with self._lock:
            cached = self._cache.get((artifact, digest))
            if cached is not None and cached[0].stamp == stamp:
                self._cache.move_to_end((artifact, digest))
                return cached[0]
            key = artifact, digest, stamp
            pending = self._loading.get(key)
            owner = pending is None
            if owner:
                pending = self._loading[key] = Future()
        if not owner:
            return pending.result()
        try:
            with self._verifications:
                result = self._load(artifact, digest, path, stamp)
            pending.set_result(result)
            return result
        except BaseException as exc:
            pending.set_exception(exc)
            raise
        finally:
            with self._lock:
                self._loading.pop(key, None)

    def _load(self, artifact, digest, path, stamp):
        indexed = self._read_index(path, stamp, digest)
        if indexed is not None:
            # The index checksum protects the index itself. Verify the archived
            # bytes once per cache residency before trusting it after restart.
            observed = hashlib.sha256()
            with path.open("rb") as stream:
                indexed.check(stream)
                while chunk := stream.read(source_index.LIMIT):
                    observed.update(chunk)
                indexed.check(stream)
            if observed.hexdigest() != digest:
                return None
            return self._remember(artifact, digest, indexed)
        # A missing or damaged index requires rehashing the archived bytes.
        try:
            source = source_index.Source(path, stamp)
        except source_index.UnsupportedSource:
            # Older archives may predate source validation. Never expose
            # invalid bytes through a restored source index.
            return None
        if source.hash != digest:
            return None
        self._write_index(source)
        return self._remember(artifact, digest, source)
