"""Sparse line and byte checkpoints for UTF-8 LF/CRLF sources, 1-based coordinates."""
import codecs
import hashlib
import os
import re
import sys
import threading
from contextlib import ExitStack, nullcontext
from concurrent.futures import Future, ThreadPoolExecutor, TimeoutError, wait
from array import array
from bisect import bisect_left, bisect_right, insort
from collections import OrderedDict
from functools import lru_cache
from operator import itemgetter
from pathlib import Path
from .search_blocks import search_blocks

STRIDE = 256
SV_CONTEXT_LOOKAHEAD_BLOCKS = 64
MARKDOWN_CONTEXT_LOOKAHEAD_BLOCKS = 8
PAGE = 192
LIMIT = 2**20
OFFSET_CHECKSUM_VERSION = b"utf8-lf-crlf-v3\0"
OFFSET_CACHE_LIMIT = 8192
PREVIEW_CACHE_BYTES = 8 * 1024 * 1024
PREVIEW_CACHE_PAGES = 64
LINE_BLOCK_CACHE_BYTES = 8 * LIMIT
LINE_BLOCK_CACHE_COUNT = 1024
_line_blocks = OrderedDict()
_line_block_builds = {}
_line_block_seen = OrderedDict()
_line_block_lock = threading.Lock()
_line_block_bytes = 0
_verification_lock = threading.Lock()
_verification_builds = {}
_source_cache_init_lock = threading.Lock()
INVALID_COLUMN = (1 << 64) - 1
FENCE_MARKER = re.compile(rb"`{3,}|~{3,}")


def normalized_prefix_end(text, limit):
    """Find a normalized code-point boundary using bounded block counts."""
    start, remaining = 0, limit
    while start < len(text) and remaining > 0:
        end = min(start + 65536, len(text))
        if end < len(text) and text[end-1:end+1] == "\r\n":
            end += 1
        block = text[start:end]
        pairs = block.count("\r\n")
        count = len(block) - pairs
        if count <= remaining:
            start, remaining = end, remaining - count
            continue
        # Search only the final block. Counting every prefix of the entire
        # multi-MiB window made CRLF-heavy searches unnecessarily expensive.
        lo, hi = 0, min(len(block), remaining + pairs)
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if mid - block.count("\r\n", 0, mid) <= remaining:
                lo = mid
            else:
                hi = mid - 1
        if block[lo-1:lo+1] == "\r\n":
            lo -= 1
        return start + lo
    return start


def markdown_table_cells(text):
    """Split pipe cells using the viewer's escape and code-span rules."""
    if "|" not in text:
        return []
    # Most specification tables have no escaped pipes or inline code.
    # Let the string implementation split those rows in C.
    if "\\" not in text and "`" not in text:
        parts = text.split("|")
        start = int(not parts[0].strip())
        end = len(parts) - int(not parts[-1].strip())
        return parts[start:end] or [""]
    return _markdown_table_cells_complex(text)


def _markdown_table_cells_complex(text):
    runs, following, nearest = [], {}, {}
    i = 0
    while i < len(text):
        if text[i] != "`":
            i += 1
            continue
        start = i
        while i < len(text) and text[i] == "`":
            i += 1
        runs.append((start, i))
    for start, end in reversed(runs):
        following[start] = nearest.get(end - start, end)
        nearest[end - start] = end
    pipes, i = [], 0
    while i < len(text):
        if text[i] == "\\":
            i += 2
        elif text[i] == "`":
            end = i + 1
            while end < len(text) and text[end] == "`":
                end += 1
            i = following.get(i, end)
        else:
            if text[i] == "|":
                pipes.append(i)
            i += 1
    if not pipes:
        return []
    start = pipes[0] if not text[:pipes[0]].strip() else -1
    end = pipes[-1] if not text[pipes[-1]+1:].strip() else len(text)
    bounds = [start, *(p for p in pipes if start < p < end), end]
    return [text[a+1:b] for a, b in zip(bounds, bounds[1:])]


def line_block_weight(offsets, lines):
    return sys.getsizeof(offsets) + (
        sys.getsizeof(lines) + sum(map(sys.getsizeof, lines)) if lines is not None else 0)


def fence_markers(raw):
    """Find line-leading fences without matching every line of ordinary prose."""
    if b'```' not in raw and b'~~~' not in raw:
        return
    for match in FENCE_MARKER.finditer(raw):
        start = match.start()
        prefix = start
        while prefix > 0 and start - prefix < 4 and raw[prefix - 1] == 32:
            prefix -= 1
        if start - prefix > 3 or (prefix and raw[prefix - 1] != 10):
            continue
        end = len(raw)
        marker_end = min(match.end(), end)
        for separator in (b"\n", b"\r"):
            boundary = raw.find(separator, marker_end, end)
            if boundary >= 0:
                end = boundary
        tail = raw[marker_end:end]
        yield raw[start:marker_end], tail


def fence_tail_content(stream, prefix, tail):
    """Consume a long physical line and detect content after a fence marker."""
    content = bool(tail.strip())
    ended = b'\r' in prefix or b'\n' in prefix
    chunk = prefix
    while chunk and not chunk.endswith(b'\n'):
        chunk = stream.readline(64 * 1024)
        if not ended:
            part = re.split(rb'[\r\n]', chunk, maxsplit=1)
            content = content or bool(part[0].strip())
            ended = len(part) > 1
    return content


def advance_fence(state, marker, tail):
    char, count = chr(marker[0]), len(marker)
    if state is None:
        return [char, count]
    if char == state[0] and count >= state[1] and not tail.strip():
        return None
    return state


class LexStateCache(dict):
    """Sparse lexer checkpoints, ordered for logarithmic predecessor lookup.

    The owning source holds its cache lock while reading or writing this cache.
    """
    def __init__(self, initial):
        super().__init__({1: initial})
        self.positions = [1]

    def __setitem__(self, line, state):
        if line not in self:
            if line > self.positions[-1]:
                self.positions.append(line)
            else:
                insort(self.positions, line)
        super().__setitem__(line, state)

    def checkpoint(self, first):
        line = self.positions[bisect_right(self.positions, first) - 1]
        return line, self[line]


class ColumnOffsets(OrderedDict):
    """LRU of source coordinates with a per-line predecessor index.

    Mutations and queries are protected by the owning source's cache lock.
    """
    def __init__(self):
        super().__init__()
        self.columns = {}
        self.byte_positions = []

    def __setitem__(self, key, value):
        if key not in self:
            line, column = key
            insort(self.columns.setdefault(line, []), column)
        else:
            old = (self[key], *key)
            self.byte_positions.pop(bisect_left(self.byte_positions, old))
        insort(self.byte_positions, (value, *key))
        super().__setitem__(key, value)

    def popitem(self, last=True):
        key, value = super().popitem(last=last)
        line, column = key
        columns = self.columns[line]
        columns.pop(bisect_left(columns, column))
        if not columns:
            del self.columns[line]
        self.byte_positions.pop(bisect_left(self.byte_positions, (value, *key)))
        return key, value

    def clear(self):
        super().clear()
        self.columns.clear()
        self.byte_positions.clear()

    def predecessor(self, line, column):
        columns = self.columns.get(line, ())
        index = bisect_right(columns, column)
        if index:
            col = columns[index - 1]
            return col, self[line, col]
        return None

    def byte_predecessor(self, offset):
        index = bisect_right(self.byte_positions, offset, key=itemgetter(0))
        if index:
            pos, line, column = self.byte_positions[index - 1]
            return line, column, pos
        return None


class Changed(Exception):
    pass


class IndexCancelled(Exception):
    """Raised when cooperative indexing cancellation is requested."""


class UnsupportedSource(ValueError):
    """A source cannot be indexed safely, but its raw identity is known."""

    def __init__(self, message, digest):
        super().__init__(message)
        self.digest = digest
        self.reason = None


class UnsupportedNewline(UnsupportedSource):
    def __init__(self, digest):
        super().__init__("Unsupported standalone CR newline; use LF or CRLF", digest)
        self.reason = "newline"


class UnsupportedEncoding(UnsupportedSource):
    def __init__(self, digest):
        super().__init__("Invalid UTF-8 source; provide a UTF-8 copy", digest)
        self.reason = "encoding"


class ValidationReader:
    """Scoped reader for validating many anchors against one source version."""
    def __init__(self, source):
        self.source = source
        self.stream = None
        self.blocks = OrderedDict()
        self.cached_bytes = 0
        self.text_lines = OrderedDict()
        self.text_bytes = 0

    def __enter__(self):
        self.stream = self.source.path.open("rb")
        try:
            self.source.check(self.stream)
        except BaseException:
            self.stream.close()
            raise
        return self

    def __exit__(self, exc_type, exc, tb):
        try:
            if exc_type is None:
                self.source.check(self.stream)
        finally:
            self.stream.close()
            self.blocks.clear()
            self.text_lines.clear()
            self.cached_bytes = 0
            self.text_bytes = 0

    def __getattr__(self, name):
        return getattr(self.source, name)

    def _line_block(self, line):
        if not isinstance(line, int) or isinstance(line, bool) or not 1 <= line <= self.source.lines:
            raise ValueError("Invalid source coordinate")
        block, row = divmod(line - 1, STRIDE)
        start = self.source.offsets[block]
        if block not in self.blocks:
            end = (self.source.offsets[block + 1] if block + 1 < len(self.source.offsets)
                   else self.source.stamp[2])
            if end - start > LIMIT:
                return None
            self.stream.seek(start)
            raw = self.stream.read(end - start)
            lines = raw.split(b"\n")
            offsets = array("I", [0])
            for part in lines[:-1]:
                offsets.append(offsets[-1] + len(part) + 1)
            # split() retains separate byte objects, not the original raw buffer.
            size = sys.getsizeof(lines) + sum(sys.getsizeof(part) for part in lines) + sys.getsizeof(offsets)
            self.blocks[block] = (lines, offsets, size)
            self.cached_bytes += size
            while self.cached_bytes > 8 * LIMIT and len(self.blocks) > 1:
                _, (_, _, size) = self.blocks.popitem(last=False)
                self.cached_bytes -= size
        self.blocks.move_to_end(block)
        lines, offsets, _ = self.blocks[block]
        if row >= len(lines):
            raise ValueError("Invalid source coordinate")
        return lines, row, start + offsets[row]

    def _text_line(self, line, raw):
        """Cache decoded lines and sparse UTF-8 offsets within the reader lease."""
        if line in self.text_lines:
            self.text_lines.move_to_end(line)
            return self.text_lines[line][:2]
        text = raw.removesuffix(b"\r").decode("utf8")
        offsets = None
        if not text.isascii() and len(text) > STRIDE:
            offsets = array("I", [0])
            for i in range(0, len(text) - STRIDE + 1, STRIDE):
                offsets.append(offsets[-1] + len(text[i:i + STRIDE].encode("utf8")))
        size = sys.getsizeof(text) + (sys.getsizeof(offsets) if offsets is not None else 0) + 64
        if size <= 2 * LIMIT:
            while self.text_lines and self.text_bytes + size > 2 * LIMIT:
                _, (_, _, removed) = self.text_lines.popitem(last=False)
                self.text_bytes -= removed
            self.text_lines[line] = (text, offsets, size)
            self.text_bytes += size
        return text, offsets

    def byte_offset(self, line, column=1):
        if not isinstance(column, int) or isinstance(column, bool) or column < 1:
            raise ValueError("Invalid source coordinate")
        block = self._line_block(line)
        if block is None:
            # Oversized blocks cannot be cached as lines. Keep using this
            # lease's checked stream instead of opening a file per coordinate.
            return self.source._byte_offset(self.stream, line, column)
        lines, row, start = block
        text, offsets = self._text_line(line, lines[row])
        if column > len(text) + 1:
            raise ValueError("Column out of range")
        position = column - 1
        if text.isascii():
            return start + position
        block = position // STRIDE if offsets is not None else 0
        prefix = offsets[block] if offsets is not None else 0
        return start + prefix + len(text[block * STRIDE:position].encode("utf8"))

    def range_text(self, first, column, last, end_column, max_bytes=65536):
        if not 0 <= last - first < PAGE or (first == last and column >= end_column):
            raise ValueError("Invalid source range")
        if first != last:
            start = self.byte_offset(first, column)
            end = self.byte_offset(last, end_column)
            if not 0 < end - start <= max_bytes:
                raise ValueError("Source range exceeds preview limit")
            if (first - 1) // STRIDE == (last - 1) // STRIDE:
                # The scoped reader already holds these raw lines. Avoid a seek
                # and disk read for every overlapping multiline anchor.
                block = self._line_block(first)
                if block is not None:
                    lines, row, line_start = block
                    last_row = row + last - first
                    last_start = self.source.offsets[(last - 1) // STRIDE]
                    # The next line's absolute position comes from the cached
                    # block offsets, including the original CRLF bytes.
                    offsets = self.blocks[(first - 1) // STRIDE][1]
                    pieces = [lines[row][start - line_start:]]
                    pieces.extend(lines[row + 1:last_row])
                    pieces.append(lines[last_row][:end - last_start - offsets[last_row]])
                    raw = b"\n".join(pieces)
                    return raw.decode("utf8").replace("\r\n", "\n").replace("\r", "\n")
            self.stream.seek(start)
            raw = self.stream.read(end - start)
            if len(raw) != end - start:
                raise Changed("source range is incomplete")
            return raw.decode("utf8").replace("\r\n", "\n").replace("\r", "\n")
        if not 1 <= first <= self.source.lines:
            raise ValueError("Invalid source coordinate")
        block = self._line_block(first)
        if block is None:
            start = self.byte_offset(first, column)
            end = self.byte_offset(last, end_column)
            if not 0 < end - start <= max_bytes:
                raise ValueError("Source range exceeds preview limit")
            self.stream.seek(start)
            raw = self.stream.read(end - start)
            if len(raw) != end - start:
                raise Changed("source range is incomplete")
            return raw.decode("utf8").replace("\r\n", "\n").replace("\r", "\n")
        lines, row, _ = block
        text, _ = self._text_line(first, lines[row])
        if not 1 <= column < end_column <= len(text) + 1:
            raise ValueError("Invalid source range")
        selected = text[column - 1:end_column - 1]
        if len(selected.encode("utf8")) > max_bytes:
            raise ValueError("Source range exceeds preview limit")
        return selected


def version(st):
    return st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns


@lru_cache(maxsize=STRIDE)
def line_block(n):
    # Anchored match only. Never retry a failed match at every byte of a long line.
    return re.compile(rb"(?:[^\n]*\n){%d}" % n)


def index_size(lines, size):
    # One uint64 per line block and (line, Unicode column, byte) per interior MiB.
    return 8 * (1 + (lines - 1) // STRIDE + 3 * (max(0, size - 1) // LIMIT))


class Checkpoints:
    """Compact triples of unsigned 64-bit values, searchable like tuples."""
    __slots__ = ("values",)

    def __init__(self, values):
        if len(values) % 3:
            raise ValueError("Invalid checkpoint data")
        self.values = values

    def __len__(self):
        return len(self.values) // 3

    def __getitem__(self, index):
        if isinstance(index, slice):
            return tuple(self[i] for i in range(*index.indices(len(self))))
        if index < 0:
            index += len(self)
        if not 0 <= index < len(self):
            raise IndexError(index)
        start = index * 3
        return self.values[start], self.values[start + 1], self.values[start + 2]


class Source:
    # Keep the fields present on every indexed file out of the instance
    # dictionary. Optional caches still use __dict__ on first access.
    __slots__ = ("path", "stamp", "lines", "hash", "lf_hash", "offsets",
                 "_checkpoints", "_preview_bytes", "__dict__", "__weakref__")

    _lazy_cache_factories = {
        "_cache_lock": threading.Lock,
        "_search_slots": lambda: threading.BoundedSemaphore(2),
        "_sv_scan_lock": threading.Lock, "_fence_scan_lock": threading.Lock,
        "_search_builds": dict, "_preview_builds": dict,
        "_preview_pages": OrderedDict, "_column_offsets": ColumnOffsets,
        "_byte_offset_cache": OrderedDict, "_search_pages": OrderedDict,
        "_empty_searches": OrderedDict, "_empty_scans": OrderedDict,
    }

    def __getattr__(self, name):
        factory = self._lazy_cache_factories.get(name)
        if factory is None:
            raise AttributeError(name)
        # Multiple requests can first access the same source concurrently.
        # Publish one shared cache or lock before any caller uses it.
        with _source_cache_init_lock:
            if name not in self.__dict__:
                self.__dict__[name] = factory()
            return self.__dict__[name]

    def _init_caches(self):
        # Most indexed files are never searched. Allocate their locks and
        # search slots on first use, together with the other lazy caches.
        self._preview_bytes = 0

    def _init_lex_state(self, name):
        # Most indexed files never open in a syntax-aware viewer. Allocate
        # checkpoint maps only on first use, sharing them across readers.
        if name in self.__dict__:
            return
        with _source_cache_init_lock:
            if name not in self.__dict__:
                initial = {"_fence_states": None, "_markdown_block_states": (None, False, False, False, 0),
                           "_sv_states": {"block": False, "string": False}}
                self.__dict__[name] = LexStateCache(initial[name])

    def __init__(self, path, stamp, cancel_event=None):
        self.path, self.stamp = path, stamp
        self._init_caches()
        self.offsets = array("Q", [0])
        checkpoints = array("Q")
        column, incomplete = 1, b""
        sha = None
        raw_sha = hashlib.sha256()
        unsupported_newline = False
        invalid_encoding = False
        decoder = None
        with path.open("rb") as stream:
            count = offset = 0
            pending = b""
            while chunk := stream.read(LIMIT):
                if cancel_event is not None and cancel_event.is_set():
                    raise IndexCancelled("source indexing canceled")
                # LF-only sources share the raw digest. Start a separate
                # normalized digest at the first CR, cloning the common prefix.
                if sha is None and b"\r" in chunk:
                    sha = raw_sha.copy()
                raw_sha.update(chunk)
                # Validate across chunk boundaries before indexing. ASCII is
                # the common RTL case and needs no decoded allocation.
                if not invalid_encoding:
                    try:
                        if decoder is None and not chunk.isascii():
                            decoder = codecs.getincrementaldecoder("utf8")()
                        if decoder is not None:
                            decoder.decode(chunk, final=False)
                    except UnicodeDecodeError:
                        invalid_encoding = True
                chunk = pending + chunk
                pending = b"\r" if chunk.endswith(b"\r") else b""
                if pending:
                    chunk = chunk[:-1]
                # Coordinates are indexed by LF. A standalone CR would be
                # interpreted as a newline by text readers but not by the
                # offset index, producing incorrect search and trace jumps.
                if b"\r" in chunk and re.search(rb"\r(?!\n)", chunk):
                    unsupported_newline = True
                if unsupported_newline or invalid_encoding:
                    continue
                if sha is not None:
                    sha.update(chunk.replace(b"\r\n", b"\n"))
                start = 0
                need = STRIDE - count % STRIDE
                while match := line_block(need).match(chunk, start):
                    count += need
                    start = match.end()
                    self.offsets.append(offset + start)
                    need = STRIDE
                count += chunk.count(b"\n", start)
                offset += len(chunk)
                if offset + len(pending) < stamp[2]:
                    # Count just the unfinished line. Keep a split UTF-8 character
                    # with the next chunk, as for the pending CR of a CRLF pair.
                    last_lf = chunk.rfind(b"\n")
                    if last_lf >= 0:
                        column, incomplete = 1, b""
                    tail = incomplete + chunk[last_lf + 1:]
                    if column != INVALID_COLUMN:
                        try:
                            # Wide ASCII RTL lines need no decoded copy just
                            # to count Unicode columns at a checkpoint.
                            if tail.isascii():
                                column += len(tail)
                                incomplete = b""
                            else:
                                text, used = codecs.utf_8_decode(tail, "strict", False)
                                column += len(text)
                                incomplete = tail[used:]
                        except UnicodeDecodeError:
                            # Still allow byte-based line seeking past malformed input.
                            column, incomplete = INVALID_COLUMN, b""
                    checkpoints.extend((count + 1, column, offset - len(incomplete)))
            if pending:
                unsupported_newline = True
            if decoder is not None and not invalid_encoding:
                try:
                    decoder.decode(b"", final=True)
                except UnicodeDecodeError:
                    invalid_encoding = True
            self.check(stream)
        if invalid_encoding:
            raise UnsupportedEncoding(raw_sha.hexdigest())
        if unsupported_newline:
            raise UnsupportedNewline(raw_sha.hexdigest())
        self.lines = count + 1
        self._checkpoints = Checkpoints(checkpoints)
        self.hash = raw_sha.hexdigest()
        self.lf_hash = (sha or raw_sha).hexdigest()

    def pack_index(self):
        values = self.offsets[:]
        values.extend(self._checkpoints.values)
        if sys.byteorder != "little":
            values.byteswap()
        return values.tobytes()

    def unpack_index(self, data):
        values = array("Q", data)
        if sys.byteorder != "little":
            values.byteswap()
        count = 1 + (self.lines - 1) // STRIDE
        self.offsets = values[:count]
        self._checkpoints = Checkpoints(values[count:])

    def check(self, stream):
        if version(os.fstat(stream.fileno())) != self.stamp or version(self.path.stat()) != self.stamp:
            raise Changed

    def check_cached_path(self):
        # Cached search results have no open stream to validate. Check the
        # current path identity before returning data from the indexed version.
        if version(self.path.stat()) != self.stamp:
            raise Changed

    def coordinate_at_byte(self, offset):
        """Translate a UTF-8 byte boundary to its 1-based line and Unicode column."""
        if not isinstance(offset, int) or isinstance(offset, bool) or not 0 <= offset <= self.stamp[2]:
            raise ValueError("source byte offset is out of range")
        block = bisect_right(self.offsets, offset) - 1
        line, column, start = block * STRIDE + 1, 1, self.offsets[block]
        index = bisect_right(self._checkpoints, offset, key=itemgetter(2))
        if index and self._checkpoints[index - 1][2] > start:
            line, column, start = self._checkpoints[index - 1]
        with self._cache_lock:
            cached = self._column_offsets.byte_predecessor(offset)
        if cached and cached[2] == offset:
            self.check_cached_path()
            return cached[0], cached[1]
        if cached and cached[2] > start:
            line, column, start = cached
        with self.path.open("rb") as stream:
            self.check(stream)
            stream.seek(start)
            prefix = stream.read(offset - start)
            self.check(stream)
        newlines = prefix.count(b"\n")
        if newlines:
            column = 1
            prefix = prefix[prefix.rfind(b"\n") + 1:]
        if column == INVALID_COLUMN:
            raise ValueError("Invalid source encoding")
        result = line + newlines, column + len(prefix.removesuffix(b"\r").decode("utf8"))
        # An offset between CR and LF is not a canonical source coordinate.
        if offset - start >= 4096 and not prefix.endswith(b"\r"):
            self._remember_column(self._column_offsets, *result, offset)
        return result

    def byte_offset(self, line, column=1):
        """Translate a 1-based Unicode column to a raw byte offset without loading the file."""
        # Cached coordinates belong to the indexed version. Avoid opening a
        # stream for repeated anchor navigation, while checking path identity.
        if type(line) is int and type(column) is int:
            key = (line, column)
            with self._cache_lock:
                cached = self._byte_offset_cache.get(key)
                if cached is not None:
                    self._byte_offset_cache.move_to_end(key)
            if cached is not None:
                self.check_cached_path()
                return cached
        with self.path.open("rb") as stream:
            self.check(stream)
            result = self._byte_offset(stream, line, column)
            self.check(stream)
            return result

    def _byte_offset(self, stream, line, column):
        """Resolve a coordinate on a caller-owned, version-checked stream."""
        if (not isinstance(line, int) or isinstance(line, bool) or not 1 <= line <= self.lines
                or not isinstance(column, int) or isinstance(column, bool) or column < 1):
            raise ValueError("Invalid source coordinate")
        cache = self._byte_offset_cache
        key = (line, column)
        with self._cache_lock:
            if key in cache:
                cache.move_to_end(key)
                return cache[key]
        prior = self._prior_column(line, column)
        if prior:
            base_column, start = prior
            stream.seek(start)
        else:
            base_column = 1
            self._seek_line(stream, line)
            start = stream.tell()
        remaining, offset, pending = column - base_column, start, b""
        final = True
        while remaining:
            # A Unicode character uses at most four UTF-8 bytes. Avoid
            # reading and decoding 64 KiB for the usual short anchor.
            chunk = stream.readline(min(64 * 1024, remaining * 4 + 2))
            data = pending + chunk
            final = not chunk or chunk.endswith(b"\n")
            text, consumed = codecs.utf_8_decode(data, "strict", final)
            if not final and text.endswith("\r"):
                text = text[:-1]
                consumed -= 1
            if final:
                text = text.removesuffix("\n").removesuffix("\r")
            if remaining <= len(text):
                offset += len(text[:remaining].encode("utf8"))
                break
            if final:
                raise ValueError("Column out of range")
            remaining -= len(text)
            offset += consumed
            pending = data[consumed:]
        # Never publish coordinates derived from a changed file.
        self.check(stream)
        if prior or not final or offset - start >= 64 * 1024:
            self._remember_column(self._column_offsets, line, column, offset)
        with self._cache_lock:
            cache[key] = offset
            cache.move_to_end(key)
            while len(cache) > OFFSET_CACHE_LIMIT:
                cache.popitem(last=False)
        return offset

    def _prior_column(self, line, column):
        index = bisect_left(self._checkpoints, (line, column + 1))
        prior = None
        if index:
            ln, col, pos = self._checkpoints[index - 1]
            if ln == line and col != INVALID_COLUMN:
                prior = col, pos
        with self._cache_lock:
            cached = self._column_offsets.predecessor(line, column)
            if cached and (prior is None or cached[0] > prior[0]):
                prior = cached
        return prior

    def range_text(self, first, column, last, end_column, max_bytes=65536):
        """Read an exclusive Unicode span with a bounded response size."""
        if not 0 <= last - first < PAGE or (first == last and column >= end_column):
            raise ValueError("Invalid source range")
        with self.path.open("rb") as stream:
            self.check(stream)
            start = self._byte_offset(stream, first, column)
            end = self._byte_offset(stream, last, end_column)
            if not 0 < end - start <= max_bytes:
                raise ValueError("Source range exceeds preview limit")
            stream.seek(start)
            data = stream.read(end - start)
            self.check(stream)
        return data.decode("utf8").replace("\r\n", "\n").replace("\r", "\n")

    def read(self, first, size):
        if not 1 <= first <= self.lines or not 1 <= size <= PAGE:
            raise ValueError("Invalid line window")
        cached = self._read_line_blocks(first, size)
        if cached is not None:
            return cached
        with self.path.open("rb") as stream:
            self.check(stream)
            self._seek_line(stream, first)
            result = []
            remaining = LIMIT
            for _ in range(min(size, self.lines - first + 1)):
                raw = stream.readline(remaining + 1)
                remaining -= len(raw)
                if remaining < 0:
                    raise ValueError("Line window exceeds 1 MiB")
                result.append(raw.removesuffix(b"\n").removesuffix(b"\r").decode("utf8"))
            self.check(stream)
            return result

    def overview(self, max_bins=512):
        """Summarize indexed line blocks without reading the source text."""
        if type(max_bins) is not int or not 1 <= max_bins <= 512:
            raise ValueError("Invalid overview size")
        with self.path.open("rb") as stream:
            self.check(stream)
            count = len(self.offsets)
            step = max(1, (count + max_bins - 1) // max_bins)
            bins = []
            for start in range(0, count, step):
                stop = min(count, start + step)
                first = start * STRIDE + 1
                end = min(self.lines + 1, stop * STRIDE + 1)
                byte_end = self.offsets[stop] if stop < count else self.stamp[2]
                bins.append([first, end, byte_end - self.offsets[start]])
            self.check(stream)
        return dict(lines=self.lines, bins=bins, kind="line_byte_density")

    def _read_line_blocks(self, first, size):
        """Reuse adjacent cached blocks for viewport windows crossing a boundary."""
        count = min(size, self.lines - first + 1)
        first_block = (first - 1) // STRIDE
        last_block = (first + count - 2) // STRIDE
        blocks = []
        with ExitStack() as stack:
            stream = None
            for block in range(first_block, last_block + 1):
                key = self.path, self.stamp, self.hash, block
                with _line_block_lock:
                    entry = _line_blocks.get(key)
                    if entry is not None:
                        _line_blocks.move_to_end(key)
                    elif key in _line_block_seen:
                        _line_block_seen.move_to_end(key)
                        # Repeated jumps to the same single line do not justify
                        # decoding an entire block. Promote when another line
                        # in the block is requested or a viewport needs it.
                        repeated = size != 1 or _line_block_seen[key] != first
                    else:
                        _line_block_seen[key] = first if size == 1 else None
                        if len(_line_block_seen) > 2048:
                            _line_block_seen.popitem(last=False)
                        repeated = False
                if entry is None or entry[1] is None:
                    start = self.offsets[block]
                    end = self.offsets[block + 1] if block + 1 < len(self.offsets) else self.stamp[2]
                    if (entry is None and not repeated) or end - start > 64 * 1024:
                        return None
                    # Reuse one checked handle across adjacent block builds.
                    if stream is None:
                        stream = stack.enter_context(self.path.open("rb"))
                        self.check(stream)
                    self._cached_line_block(stream, block, build=True)
                    with _line_block_lock:
                        entry = _line_blocks.get(key)
                        if entry is None or entry[1] is None:
                            return None
                blocks.append(entry)
            result = []
            row = (first - 1) % STRIDE
            for _, lines in blocks:
                take = min(count - len(result), len(lines) - row)
                result.extend(lines[row:row + take])
                row = 0
            if stream is None:
                self.check_cached_path()
            else:
                self.check(stream)
            return result if len(result) == count else None

    def _seek_line(self, stream, first):
        block, skip = divmod(first - 1, STRIDE)
        start = self.offsets[block]
        if skip:
            positions = self._cached_line_block(stream, block, build=False)
            if positions is None and skip >= 64:
                end = self.offsets[block + 1] if block + 1 < len(self.offsets) else self.stamp[2]
                # Source previews often jump repeatedly within the same block.
                # Promote a bounded block on a deep jump; oversized blocks keep
                # using the sparse checkpoints below.
                if end - start <= 64 * 1024:
                    positions = self._cached_line_block(stream, block, build=True)
            if positions is not None and skip < len(positions):
                stream.seek(start + positions[skip])
                return
        # Only column 1 is usable in the target line. Otherwise start in
        # the preceding line or earlier and consume its remaining LF.
        index = bisect_left(self._checkpoints, (first, 2))
        if index:
            line, _, pos = self._checkpoints[index - 1]
            if pos > start:
                start, skip = pos, first - line
        stream.seek(start)
        for _ in range(skip):
            while raw := stream.readline(64 * 1024):
                if raw.endswith(b"\n"):
                    break

    def _cached_line_block(self, stream, block, *, build):
        """Cache bounded intra-block offsets for repeated random source jumps.

        Oversized blocks retain the sparse checkpoint path used for long lines.
        The caller checks the source version before and after reading.
        """
        global _line_block_bytes
        key = self.path, self.stamp, self.hash, block
        with _line_block_lock:
            cached = _line_blocks.get(key)
            if cached is not None:
                _line_blocks.move_to_end(key)
                return cached[0]
            if not build:
                return None
            future = _line_block_builds.get(key)
            owner = future is None
            if owner:
                future = _line_block_builds[key] = Future()
        if not owner:
            entry = future.result()
            return entry[0] if entry is not None else None
        try:
            entry = self._build_line_block(stream, block)
        except BaseException as exc:
            with _line_block_lock:
                _line_block_builds.pop(key, None)
                future.set_exception(exc)
            raise
        with _line_block_lock:
            if entry is not None:
                _line_blocks[key] = entry
                _line_block_bytes += line_block_weight(*entry)
                while (_line_block_bytes > LINE_BLOCK_CACHE_BYTES
                       or len(_line_blocks) > LINE_BLOCK_CACHE_COUNT):
                    _, removed = _line_blocks.popitem(last=False)
                    _line_block_bytes -= line_block_weight(*removed)
            _line_block_builds.pop(key, None)
            future.set_result(entry)
        return entry[0] if entry is not None else None

    def _build_line_block(self, stream, block):
        start = self.offsets[block]
        end = self.offsets[block + 1] if block + 1 < len(self.offsets) else self.stamp[2]
        if end - start > LIMIT:
            return None
        stream.seek(start)
        raw = stream.read(end - start)
        self.check(stream)
        positions = array("I", [0])
        offset = 0
        line_count = min(STRIDE, self.lines - block * STRIDE)
        while len(positions) < line_count + 1 and (offset := raw.find(b"\n", offset)) >= 0:
            offset += 1
            positions.append(offset)
        if len(positions) < line_count + 1:
            positions.append(len(raw))
        payload = None
        if len(raw) <= 64 * 1024:
            try:
                parts = raw.decode("utf8").split("\n")
                payload = tuple(part.removesuffix("\r") for part in parts[:line_count])
            except UnicodeDecodeError:
                # Keep ordinary reads responsible for reporting malformed lines.
                pass
        return positions, payload

    def _skip_line_tail(self, stream, line):
        index = bisect_left(self._checkpoints, (line + 1,))
        if index and self._checkpoints[index - 1][2] > stream.tell():
            stream.seek(self._checkpoints[index - 1][2])
        while raw := stream.readline(64 * 1024):
            if raw.endswith(b"\n"):
                break

    def preview(self, first, size):
        """Share bounded previews across callers of this source version."""
        from concurrent.futures import Future
        if not 1 <= first <= self.lines or not 1 <= size <= PAGE:
            raise ValueError("Invalid line window")
        key = first, size
        with self._cache_lock:
            entry = self._preview_pages.get(key)
            if entry is not None:
                self._preview_pages.move_to_end(key)
                future, owner = None, False
            else:
                future = self._preview_builds.get(key)
                owner = future is None
                if owner:
                    future = self._preview_builds[key] = Future()
        if owner:
            try:
                page = self._preview_reusing(first, size)
                rows, truncated = tuple(page['rows']), tuple(page['truncated'])
                weight = (sys.getsizeof(rows) + sys.getsizeof(truncated)
                          + sum(map(sys.getsizeof, rows)) + sum(map(sys.getsizeof, truncated)))
            except BaseException as error:
                with self._cache_lock:
                    self._preview_builds.pop(key, None)
                    future.set_exception(error)
                raise
            with self._cache_lock:
                if weight <= PREVIEW_CACHE_BYTES:
                    self._preview_pages[key] = rows, truncated, weight
                    self._preview_bytes += weight
                    while (self._preview_bytes > PREVIEW_CACHE_BYTES
                           or len(self._preview_pages) > PREVIEW_CACHE_PAGES):
                        _, (_, _, removed) = self._preview_pages.popitem(last=False)
                        self._preview_bytes -= removed
                self._preview_builds.pop(key, None)
                future.set_result((rows, truncated))
            return dict(rows=list(rows), truncated=list(truncated))
        if entry is None:
            rows, truncated = future.result()
        else:
            rows, truncated, _ = entry
        # Cached pages and shared results must still match the current file.
        self.check_cached_path()
        return dict(rows=list(rows), truncated=list(truncated))

    def _preview_reusing(self, first, size):
        """Reuse the union of cached windows, reading only uncovered gaps."""
        end = min(self.lines + 1, first + size)
        with self._cache_lock:
            pages = [(start, start + len(rows), rows, truncated)
                     for (start, _), (rows, truncated, _) in self._preview_pages.items()
                     if start < end and start + len(rows) > first]
        if not pages:
            return self._preview(first, size)
        # Cached text may outlive a file replacement, including a fully covered request.
        self.check_cached_path()
        result, truncated_lines = [], []
        cursor = first
        pages.sort(key=lambda page: page[0])
        while cursor < end:
            covering = max((page for page in pages if page[0] <= cursor < page[1]),
                           key=lambda page: page[1], default=None)
            if covering is None:
                stop = min((page[0] for page in pages if page[0] > cursor), default=end)
                stop = min(stop, end)
                gap = self._preview(cursor, stop - cursor)
                result.extend(gap['rows'])
                truncated_lines.extend(gap['truncated'])
            else:
                start, last, rows, truncated = covering
                stop = min(last, end)
                result.extend(rows[cursor - start:stop - start])
                truncated_lines.extend(line for line in truncated if cursor <= line < stop)
            cursor = stop
        self.check_cached_path()
        return dict(rows=result, truncated=truncated_lines)

    def _preview(self, first, size):
        """Read bounded line prefixes, consuming long lines in chunks."""
        if not 1 <= first <= self.lines or not 1 <= size <= PAGE:
            raise ValueError("Invalid line window")
        rows, truncated = [], []
        with self.path.open("rb") as stream:
            self.check(stream)
            self._seek_line(stream, first)
            for line in range(first, min(self.lines + 1, first + size)):
                raw = stream.readline(4097)
                long_line = len(raw) > 4096 and not raw.endswith(b"\n")
                if long_line:
                    truncated.append(line)
                    prefix = raw[:4096].decode("utf8", errors="ignore")
                    if line < min(self.lines, first + size - 1):
                        self._skip_line_tail(stream, line)
                    rows.append(prefix)
                else:
                    rows.append(raw.removesuffix(b"\n").removesuffix(b"\r").decode("utf8"))
            self.check(stream)
        return dict(rows=rows, truncated=truncated)

    def columns(self, line, column=1, size=4096):
        """Read Unicode columns from one line in bounded chunks."""
        if (not isinstance(size, int) or isinstance(size, bool) or not 1 <= size <= 8192):
            raise ValueError("Invalid column window")
        # Reuse the sparse UTF-8 index and its offset cache for distant columns.
        with self.path.open("rb") as raw:
            self.check(raw)
            offset = self._byte_offset(raw, line, column)
            raw.seek(offset)
            # Four bytes per code point plus CRLF is sufficient to determine
            # whether another column exists, without reading the line tail.
            limit = size * 4 + 2
            data = raw.readline(limit)
            final = data.endswith(b"\n") or len(data) < limit
            part, consumed = codecs.utf_8_decode(data, "strict", final)
            if final:
                part = part.removesuffix("\n").removesuffix("\r")
            more = len(part) > size or consumed < len(data)
            text = part[:size]
            self.check(raw)
            if more:
                self._remember_column(self._column_offsets, line, column + len(text),
                                      offset + len(text.encode("utf8")))
            return dict(text=text, next=column + len(text) if more else None)

    def sv_context(self, first):
        # Long cold scans populate shared checkpoints. Serialize those scans
        # per source so concurrent pane requests can reuse the first result.
        if not 1 <= first <= self.lines:
            raise ValueError("Invalid source line")
        self._init_lex_state("_sv_states")
        with self._cache_lock:
            checkpoint, _ = self._sv_states.checkpoint(first)
        if first - checkpoint >= STRIDE:
            with self._sv_scan_lock:
                return self._sv_context(first)
        return self._sv_context(first)

    def _sv_context(self, first):
        """Return display lexer state before a source line, using sparse checkpoints."""
        from sael.parsers.sv_lex_context import COMMENT_ONLY_BLOCK, NON_COMMENT_LINE, scan_line, state_change_offset
        if not 1 <= first <= self.lines:
            raise ValueError("Invalid source line")
        with self._cache_lock:
            checkpoint, state = self._sv_states.checkpoint(first)
        with self.path.open("rb") as stream:
            self.check(stream)
            self._seek_line(stream, checkpoint)
            line = checkpoint
            lookahead_blocks = min(8, SV_CONTEXT_LOOKAHEAD_BLOCKS)
            while line < first:
                block = (line - 1) // STRIDE
                if ((line - 1) % STRIDE == 0 and line + STRIDE <= first
                        and block + 1 < len(self.offsets) and not any(state.values())):
                    size = self.offsets[block + 1] - self.offsets[block]
                    if size <= LIMIT:
                        offset = stream.tell()
                        raw = stream.read(size)
                        comments_only = COMMENT_ONLY_BLOCK.fullmatch(raw)
                        neutral = state_change_offset(raw) < 0
                        if neutral or comments_only:
                            blocks = 1
                            # Read a bounded look-ahead. Advance only over complete
                            # strides proven to preserve the normal lexical state.
                            stop = min(block + lookahead_blocks, (first - 1) // STRIDE, len(self.offsets) - 1,
                                       bisect_right(self.offsets, self.offsets[block] + LIMIT) - 1)
                            if stop > block + 1:
                                extra = stream.read(self.offsets[stop] - self.offsets[block + 1])
                                if comments_only:
                                    unsafe = NON_COMMENT_LINE.search(extra)
                                    unsafe_at = unsafe.start() if unsafe else -1
                                else:
                                    unsafe_at = state_change_offset(extra)
                                end = unsafe_at if unsafe_at >= 0 else len(extra)
                                blocks += extra.count(b"\n", 0, end) // STRIDE
                                stream.seek(self.offsets[block + blocks])
                                # Avoid repeatedly reading large windows in code with
                                # frequent strings or block comments.
                                lookahead_blocks = (min(SV_CONTEXT_LOOKAHEAD_BLOCKS, lookahead_blocks * 2)
                                                    if unsafe_at < 0 else max(2, min(lookahead_blocks // 2, blocks + 1)))
                            line += blocks * STRIDE
                            with self._cache_lock:
                                self._sv_states[line] = state
                            continue
                        stream.seek(offset)
                state = scan_line(stream, state)
                if line % STRIDE == 0:
                    with self._cache_lock:
                        self._sv_states[line + 1] = state
                line += 1
            self.check(stream)
        return dict(state)

    def markdown_blocks(self, first, include_math=False):
        """Fence and HTML-comment state before a line, with bounded checkpoints."""
        if not 1 <= first <= self.lines:
            raise ValueError("Invalid Markdown line")
        self._init_lex_state("_markdown_block_states")
        with self._cache_lock:
            checkpoint, _ = self._markdown_block_states.checkpoint(first)
        # Only cold scans need serialization to share newly built checkpoints.
        # A nearby checkpoint can be read independently while another scan runs.
        scan_lock = self._fence_scan_lock if first - checkpoint >= STRIDE else nullcontext()
        with scan_lock:
            with self._cache_lock:
                line, (fence, comment, math, table, previous_cells) = self._markdown_block_states.checkpoint(first)
            with self.path.open("rb") as stream:
                self.check(stream)
                self._seek_line(stream, line)
                while line < first:
                    block = (line - 1) // STRIDE
                    if ((line - 1) % STRIDE == 0 and line + STRIDE <= first
                            and block + 1 < len(self.offsets)):
                        size = self.offsets[block + 1] - self.offsets[block]
                        if size <= LIMIT:
                            raw = stream.read(size)
                            markers = (b"<!--", b"-->", b"```", b"~~~", b"$$", b"|")
                            if not any(marker in raw for marker in markers):
                                blocks = 1
                                # Read ahead over ordinary prose in one operation. Stop
                                # before the first block containing a possible state
                                # marker, leaving that block to the line parser.
                                stop = min(block + MARKDOWN_CONTEXT_LOOKAHEAD_BLOCKS,
                                           (first - 1) // STRIDE, len(self.offsets) - 1,
                                           bisect_right(self.offsets, self.offsets[block] + LIMIT) - 1)
                                if stop > block + 1:
                                    extra = stream.read(self.offsets[stop] - self.offsets[block + 1])
                                    hits = [at for marker in markers if (at := extra.find(marker)) >= 0]
                                    safe_end = (self.offsets[block + 1] + min(hits)
                                                if hits else self.offsets[stop])
                                    end_block = bisect_right(self.offsets, safe_end) - 1
                                    blocks = max(1, end_block - block)
                                    stream.seek(self.offsets[block + blocks])
                                line += blocks * STRIDE
                                table, previous_cells = False, 0
                                with self._cache_lock:
                                    for checkpoint in range(line - (blocks - 1) * STRIDE, line + 1, STRIDE):
                                        self._markdown_block_states[checkpoint] = (fence, comment, math, table, previous_cells)
                                continue
                            stream.seek(-size, os.SEEK_CUR)
                    prefix = stream.readline(64 * 1024)
                    if not prefix:
                        raise Changed("Markdown source ended early")
                    marker = re.match(rb"^ {0,3}(`{3,}|~{3,})([^\r\n]*)", prefix)
                    if fence and marker and not prefix.endswith(b'\n'):
                        content = fence_tail_content(stream, prefix, marker[2])
                        if content:
                            marker = None
                        prefix = b'\n'
                    opening = not fence and not comment and re.match(rb"^ {0,3}<!--", prefix)
                    math_marker = bool(re.fullmatch(rb" {0,3}\$\$[ \t]*(?:\r?\n)?", prefix))
                    eligible = not (fence or comment or math or opening or marker or math_marker)
                    complete = prefix.endswith(b"\n") or len(prefix) < 64 * 1024
                    cells = (markdown_table_cells(prefix.decode("utf8", errors="replace").rstrip("\r\n"))
                             if eligible and complete and b"|" in prefix else [])
                    delimiter = bool(cells and all(re.fullmatch(r"\s*:?-{3,}:?\s*", cell) for cell in cells))
                    table = bool(cells and (table or (delimiter and len(cells) == previous_cells)))
                    previous_cells = len(cells)
                    if fence:
                        if marker:
                            fence = advance_fence(fence, *marker.groups())
                    elif comment or (opening and not math):
                        start = opening.end() if opening else 0
                        comment = b"-->" not in prefix[start:]
                    elif marker and not math:
                        fence = advance_fence(None, *marker.groups())
                    elif math_marker:
                        math = not math
                    tail = prefix
                    while tail and not tail.endswith(b"\n"):
                        chunk = stream.readline(64 * 1024)
                        if comment and b"-->" in tail[-2:] + chunk:
                            comment = False
                        tail = chunk
                    line += 1
                    if (line - 1) % STRIDE == 0:
                        with self._cache_lock:
                            self._markdown_block_states[line] = (fence, comment, math, table, previous_cells)
                self.check(stream)
            result = dict(fence=fence, comment=comment)
            if include_math:
                result["math"] = math
                result["table"] = table
                result["previousCells"] = previous_cells
            return result

    def markdown_fence(self, first):
        if not 1 <= first <= self.lines:
            raise ValueError("Invalid Markdown line")
        self._init_lex_state("_fence_states")
        with self._cache_lock:
            checkpoint, _ = self._fence_states.checkpoint(first)
        if first - checkpoint >= STRIDE:
            with self._fence_scan_lock:
                return self._markdown_fence(first)
        return self._markdown_fence(first)

    def _markdown_fence(self, first):
        """Return the fenced-code state immediately before a source line."""
        if not 1 <= first <= self.lines:
            raise ValueError("Invalid Markdown line")
        states = self._fence_states
        with self._cache_lock:
            checkpoint, state = states.checkpoint(first)
        with self.path.open("rb") as stream:
            self.check(stream)
            self._seek_line(stream, checkpoint)
            line = checkpoint
            while line < first:
                block = (line - 1) // STRIDE
                if ((line - 1) % STRIDE == 0 and line + STRIDE <= first
                        and block + 1 < len(self.offsets)):
                    size = self.offsets[block + 1] - self.offsets[block]
                    if size <= LIMIT:
                        # Scan only possible fence lines in a bounded block.
                        # Ordinary prose can skip 256 Python readline calls.
                        raw = stream.read(size)
                        for marker, tail in fence_markers(raw):
                            state = advance_fence(state, marker, tail)
                        line += STRIDE
                        with self._cache_lock:
                            states[line] = state
                        continue
                prefix = stream.readline(64 * 1024)
                match = re.match(rb"^ {0,3}(`{3,}|~{3,})([^\r\n]*)", prefix)
                consumed = False
                if match and state and not prefix.endswith(b'\n'):
                    content = fence_tail_content(stream, prefix, match[2])
                    consumed = True
                    if not content:
                        state = advance_fence(state, match[1], b'')
                elif match:
                    state = advance_fence(state, *match.groups())
                if prefix and not prefix.endswith(b"\n") and not consumed:
                    self._skip_line_tail(stream, line)
                if line % STRIDE == 0:
                    with self._cache_lock:
                        states[line + 1] = state
                line += 1
            self.check(stream)
        return state

    def search_page(self, term, line=1, column=1, cancel=None):
        """Reuse bounded search pages for this immutable source version."""
        from concurrent.futures import Future, TimeoutError
        if not isinstance(term, str) or not isinstance(line, int) or not isinstance(column, int):
            raise ValueError("Invalid search arguments")
        if cancel is not None and cancel.is_set():
            raise IndexCancelled("source search canceled")
        if not 1 <= len(term) <= 128 or "\n" in term or "\r" in term or not 1 <= line <= self.lines or column < 1:
            raise ValueError("Invalid search arguments")
        with self._cache_lock:
            known_empty = False
            if (line, column) == (1, 1):
                # Searches are case-sensitive literals. If a fully scanned
                # source lacks a substring, it also lacks any term containing
                # that substring. This avoids rereading large files while
                # users extend an unsuccessful search in the viewer.
                absent = term if term in self._empty_searches else next(
                    (value for value in self._empty_searches if value in term), None)
                known_empty = absent is not None
                if known_empty:
                    self._empty_searches.move_to_end(absent)
        if known_empty:
            self.check_cached_path()
            if cancel is not None and cancel.is_set():
                raise IndexCancelled("source search canceled")
            return dict(items=[], next=None)
        key = term, line, column
        while True:
            if cancel is not None and cancel.is_set():
                raise IndexCancelled("source search canceled")
            with self._cache_lock:
                entry = self._search_pages.get(key)
                if entry is not None:
                    self._search_pages.move_to_end(key)
                    break
                future = self._search_builds.get(key)
                if future is None:
                    if self._search_slots.acquire(blocking=False):
                        future = self._search_builds[key] = Future()
                        break
                    # Wait outside the cache lock. Recheck the key after a
                    # slot becomes available so concurrent callers can join.
                    waiting_for_slot = True
                else:
                    waiting_for_slot = False
            if waiting_for_slot:
                if self._search_slots.acquire(timeout=0.05):
                    self._search_slots.release()
                continue
            # A canceled caller must not cancel the shared scan. If its owner
            # canceled, retry the scan with this caller's cancellation token.
            try:
                future.result(timeout=0.05)
            except TimeoutError:
                if future.done():
                    raise
                continue
            except IndexCancelled:
                continue
        if entry is not None:
            # A cached result must never mask a changed or replaced source.
            self.check_cached_path()
            if cancel is not None and cancel.is_set():
                raise IndexCancelled("source search canceled")
            items, next_position, checkpoint = entry
            if checkpoint is not None:
                self._remember_column(self._column_offsets, *checkpoint)
            page = {"items": [dict(item) for item in items],
                    "next": dict(next_position) if next_position else None}
            self._record_empty_search_page(term, line, column, page)
            return page
        try:
            page = self._search_page(term, line, column, cancel)
            if cancel is not None and cancel.is_set():
                raise IndexCancelled("source search canceled")
        except BaseException as error:
            with self._cache_lock:
                self._search_builds.pop(key, None)
                future.set_exception(error)
            self._search_slots.release()
            raise
        next_position = page["next"]
        with self._cache_lock:
            next_key = (next_position["line"], next_position["column"]) if next_position else None
            offset = self._column_offsets.get(next_key) if next_key else None
            checkpoint = (*next_key, offset) if offset is not None else None
            self._search_pages[key] = (tuple(dict(item) for item in page["items"]),
                                       dict(next_position) if next_position else None, checkpoint)
            self._search_pages.move_to_end(key)
            while len(self._search_pages) > 32:
                self._search_pages.popitem(last=False)
            self._search_builds.pop(key, None)
            future.set_result(None)
        self._search_slots.release()
        self._record_empty_search_page(term, line, column, page)
        return page

    def _record_empty_search_page(self, term, line, column, page):
        """Remember absence only after a continuous scan from the first line."""
        with self._cache_lock:
            position = (line, column)
            if position == (1, 1):
                self._empty_scans[term] = position
            if self._empty_scans.get(term) != position:
                return
            if page["items"]:
                self._empty_scans.pop(term, None)
                return
            following = page["next"]
            if following:
                self._empty_scans[term] = (following["line"], following["column"])
                self._empty_scans.move_to_end(term)
                if len(self._empty_scans) > 64:
                    self._empty_scans.popitem(last=False)
            else:
                self._empty_scans.pop(term, None)
                self._empty_searches[term] = True
                self._empty_searches.move_to_end(term)
                if len(self._empty_searches) > 128:
                    self._empty_searches.popitem(last=False)

    def _search_page(self, term, line=1, column=1, cancel=None):
        """Case-sensitive literal search with bounded work and a resumable cursor."""
        import io
        if not isinstance(term, str) or not 1 <= len(term) <= 128 or "\n" in term or "\r" in term:
            raise ValueError("Invalid search text")
        if not 1 <= line <= self.lines or column < 1:
            raise ValueError("Invalid search cursor")
        absent = self._search_absent_page(term, line, column, cancel)
        if absent is not None:
            return absent
        with self.path.open("rb") as raw:
            self.check(raw)
            offsets = self._column_offsets
            prior = self._prior_column(line, column)
            if prior:
                base_column, byte_pos = prior
                raw.seek(byte_pos)
            else:
                self._seek_line(raw, line)
                base_column, byte_pos = 1, raw.tell()
            stream = io.TextIOWrapper(raw, encoding="utf8", newline=None)
            remaining = column - base_column
            while remaining:
                if cancel is not None and cancel.is_set():
                    raise IndexCancelled("source search canceled")
                part = stream.readline(min(8192, remaining))
                if not part or part.endswith("\n"):
                    raise ValueError("Invalid search cursor")
                remaining -= len(part)
                byte_pos += len(part.encode("utf8"))
            items, carry, budget = [], "", 1024 * 1024
            read_size = 4096
            while budget > 0:
                if cancel is not None and cancel.is_set():
                    raise IndexCancelled("source search canceled")
                part = stream.readline(min(read_size, budget))
                if not part:
                    break
                # Dense generated lines often fill a result page immediately.
                # Start small to avoid decoding a full 64 KiB per page, then
                # use larger reads for sparse or absent matches.
                read_size = 65536
                budget -= len(part)
                # Universal newline decoding hides CRLF byte lengths. Recover the
                # raw start of a continued line before recording search cursors.
                if byte_pos is None and not part.endswith("\n"):
                    byte_pos = self.byte_offset(line, column)
                segment = carry + part
                base = column - len(carry)
                segment_byte = byte_pos - len(carry.encode("utf8")) if byte_pos is not None else None
                pos = 0
                while (at := segment.find(term, pos)) >= 0:
                    items.append(dict(line=line, column=base + at,
                                      preview=segment[max(0, at - 60):at + len(term) + 100].rstrip("\n")))
                    if len(items) == 50:
                        cursor = dict(line=line, column=base + at + 1)
                        if segment_byte is not None:
                            self._remember_column(offsets, line, cursor["column"],
                                segment_byte + len(segment[:at + 1].encode("utf8")))
                        else:
                            self._remember_column(offsets, line, cursor["column"],
                                self.byte_offset(line, cursor["column"]))
                        self.check(raw)
                        stream.detach()
                        return dict(items=items, next=cursor)
                    pos = at + 1
                if part.endswith("\n"):
                    line += 1
                    column, carry = 1, ""
                    byte_pos = None
                else:
                    column += len(part)
                    carry = segment[-(len(term) - 1):] if len(term) > 1 else ""
                    if byte_pos is not None:
                        byte_pos += len(part.encode("utf8"))
                if line > self.lines:
                    break
            self.check(raw)
            stream.detach()
            if budget <= 0 and byte_pos is not None:
                self._remember_column(offsets, line, column - len(carry),
                                      byte_pos - len(carry.encode("utf8")))
            return dict(items=items, next=dict(line=line, column=column - len(carry))
                        if budget <= 0 and line <= self.lines else None)

    def _search_absent_page(self, term, line, column, cancel):
        """Skip a bounded UTF-8 window only when the literal is definitely absent.

        Nearby hits use the normal preview and overlap handling. Distant hits
        retain enough bytes for the preview. Keep partial characters and CRLF
        boundaries for the next page.
        """
        if self.stamp[2] < 64 * 1024:
            return None
        needle = term.encode("utf8")
        offset = self.byte_offset(line, column)
        with self.path.open("rb") as stream:
            self.check(stream)
            stream.seek(offset)
            chunks, carry, length, budget = [], b"", 0, LIMIT
            before_hit = False
            while length < budget:
                if cancel is not None and cancel.is_set():
                    raise IndexCancelled("source search canceled")
                size = 4096 if length == 0 else 64 * 1024
                chunk = search_blocks.read(stream, (str(self.path), self.stamp, self.hash),
                                           min(size, budget - length))
                if not chunk:
                    break
                if not chunk.isascii():
                    # The text reader budgets Unicode characters. Allow up to
                    # four UTF-8 bytes per character before choosing a cursor.
                    budget = 4 * LIMIT
                hit = (carry + chunk).find(needle)
                if hit >= 0:
                    prefix = length - len(carry) + hit
                    # Let the text reader handle nearby matches. For distant
                    # matches, advance only to the exact UTF-8 match boundary.
                    if prefix < 64 * 1024:
                        return None
                    # Leave at least 60 Unicode characters for the preview.
                    # Decoding below also preserves a partial UTF-8 character.
                    length = prefix - 256
                    chunks.append(chunk)
                    chunks = [b"".join(chunks)[:length]]
                    before_hit = True
                    break
                chunks.append(chunk)
                length += len(chunk)
                carry = (carry + chunk)[-(len(needle) - 1):] if len(needle) > 1 else b""
            raw = b"".join(chunks)
            at_end = not before_hit and offset + length >= self.stamp[2]
            # Retain possible starts of a match crossing the page boundary.
            limit = len(raw) if at_end or before_hit else max(0, len(raw) - len(needle) + 1)
            # ASCII RTL with LF or CRLF needs no Unicode decoding. Keep a
            # trailing CR for the next page and fall back for bare CR lines.
            ascii_limit = limit - int(not at_end and raw[limit-1:limit] == b"\r")
            if (raw.isascii() and raw.count(b"\r", 0, ascii_limit)
                    == raw.count(b"\r\n", 0, ascii_limit)):
                self.check(stream)
                if at_end:
                    return dict(items=[], next=None)
                if not ascii_limit:
                    return None
                newlines = raw.count(b"\n", 0, ascii_limit)
                next_line = line + newlines
                next_column = (ascii_limit - raw.rfind(b"\n", 0, ascii_limit)
                               if newlines else column + ascii_limit)
                self._remember_column(self._column_offsets, next_line, next_column, offset + ascii_limit)
                return dict(items=[], next=dict(line=next_line, column=next_column))
            # A byte boundary may split a UTF-8 character. Decode only complete
            # characters and resume from the consumed byte offset. A UTF-8
            # literal cannot begin inside another valid character.
            text, used = codecs.utf_8_decode(raw[:limit], "strict", at_end)
            if text.endswith("\r") and not at_end:
                text, used = text[:-1], used - 1
            # Bare CR has different universal-newline semantics. Use the
            # existing text reader for such files.
            if "\r" in text.replace("\r\n", ""):
                return None
            if not raw.isascii():
                # Limit the same normalized character budget as the text
                # reader, retaining an exact raw-byte cursor for CRLF.
                if len(text) - text.count("\r\n") > LIMIT:
                    text = text[:normalized_prefix_end(text, LIMIT)]
                    used = len(text.encode("utf8"))
                    at_end = False
            text = text.replace("\r\n", "\n")
            self.check(stream)
        if at_end:
            return dict(items=[], next=None)
        if not used:
            return None
        newlines = text.count("\n")
        next_line = line + newlines
        next_column = len(text.rsplit("\n", 1)[-1]) + (1 if newlines else column)
        self._remember_column(self._column_offsets, next_line, next_column, offset + used)
        return dict(items=[], next=dict(line=next_line, column=next_column))

    def _remember_column(self, offsets, line, column, offset):
        with self._cache_lock:
            offsets[line, column] = offset
            offsets.move_to_end((line, column))
            while len(offsets) > 128:
                offsets.popitem(last=False)


_global_search_slots = threading.BoundedSemaphore(2)
_global_search_work_slots = threading.BoundedSemaphore(8)
_global_search_pool = ThreadPoolExecutor(max_workers=8, thread_name_prefix="sael-source-search")


def _submit_source_search(source, term, line, column, token, speculative=False):
    """Bound queued and running work, including abandoned speculative reads."""
    acquired = speculative and _global_search_work_slots.acquire(blocking=False)
    if speculative and not acquired:
        return None
    while not acquired and not _global_search_work_slots.acquire(timeout=0.05):
        if token.is_set():
            raise IndexCancelled("source search canceled")
    if token.is_set():
        _global_search_work_slots.release()
        raise IndexCancelled("source search canceled")

    def run():
        try:
            if token.is_set():
                raise IndexCancelled("source search canceled")
            return source.search_page(term, line, column, cancel=token)
        finally:
            _global_search_work_slots.release()

    try:
        return _global_search_pool.submit(run)
    except BaseException:
        _global_search_work_slots.release()
        raise


def global_source_page(catalog, sources, term, index=0, line=1, column=1, cancel=None):
    """Bound concurrent catalog scans across HTTP requests."""
    while not _global_search_slots.acquire(timeout=0.05):
        if cancel is not None and cancel.is_set():
            raise IndexCancelled("source search canceled")
    try:
        if cancel is not None and cancel.is_set():
            raise IndexCancelled("source search canceled")
        return _global_source_page(catalog, sources, term, index, line, column, cancel)
    finally:
        _global_search_slots.release()


def _global_source_page(catalog, sources, term, index=0, line=1, column=1, cancel=None):
    """Search bounded source windows with look-ahead and stable catalog order."""
    if (not isinstance(term, str) or not 1 <= len(term) <= 128 or "\n" in term or "\r" in term
            or not 0 <= index <= len(catalog) or min(line, column) < 1):
        raise ValueError("Invalid global source search")
    stop = threading.Event()

    class SearchCancellation:
        def is_set(self):
            return stop.is_set() or (cancel is not None and cancel.is_set())

    token = SearchCancellation()
    # Reuse worker threads across cursor pages. The two request slots each
    # submit at most four tasks, keeping the shared pool bounded.
    tasks = []
    try:
        end = min(index + 32, len(catalog))
        windows = 0
        while index < end:
            if token.is_set():
                raise IndexCancelled("source search canceled")
            # Each speculative read uses the same immutable snapshot and
            # stops when an earlier catalog entry supplies a result.
            tasks = []
            for i in range(index, min(index + 4, end)):
                start_line, start_column = (line, column) if i == index else (1, 1)
                task = _submit_source_search(sources[catalog[i]["id"]], term,
                                             start_line, start_column, token, speculative=bool(tasks))
                if task is None:
                    break
                tasks.append(task)
            for task in tasks:
                if token.is_set():
                    raise IndexCancelled("source search canceled")
                file = catalog[index]
                while True:
                    if token.is_set():
                        raise IndexCancelled("source search canceled")
                    try:
                        page = task.result(timeout=0.05)
                        break
                    except TimeoutError:
                        if task.done():
                            page = task.result()  # Propagate a worker error, if any.
                            break
                windows += 1
                file_windows = 1
                # Empty windows in a large file need no browser round trip.
                # Bound both per-file and request work, and retain the exact
                # source cursor when the budget is exhausted.
                while (not page["items"] and page["next"] and file_windows < 8
                       and windows < 32):
                    if token.is_set():
                        raise IndexCancelled("source search canceled")
                    page = sources[file["id"]].search_page(term, **page["next"], cancel=token)
                    windows += 1
                    file_windows += 1
                if token.is_set():
                    raise IndexCancelled("source search canceled")
                if page["next"]:
                    cursor = dict(index=index, position=page["next"])
                else:
                    cursor = (dict(index=index + 1, position=dict(line=1, column=1))
                              if index + 1 < len(catalog) else None)
                if page["items"] or page["next"]:
                    return dict(file=file if page["items"] else None, items=page["items"],
                                next=cursor, index=index, total=len(catalog))
                index += 1
                line, column = 1, 1
                if windows >= 32:
                    cursor = (dict(index=index, position=dict(line=1, column=1))
                              if index < len(catalog) else None)
                    return dict(file=None, items=[], next=cursor, index=index, total=len(catalog))
    finally:
        stop.set()
        # Queued work must run its cancellation check to release its slot.
        # Running reads observe the same token. Neither delays this response.
    if cancel is not None and cancel.is_set():
        raise IndexCancelled("source search canceled")
    cursor = dict(index=index, position=dict(line=line, column=column)) if index < len(catalog) else None
    return dict(file=None, items=[], next=cursor, index=index, total=len(catalog))


_indexed_lock = threading.Lock()
_indexed_builds = {}
# Large files require a full validation scan. Bound distinct simultaneous scans
# while retaining per-file single-flight sharing.
_indexed_build_slots = threading.BoundedSemaphore(4)
_indexed_sources = OrderedDict()
_indexed_bytes = 0
INDEXED_CACHE_BYTES = 64 * LIMIT
INDEXED_CACHE_COUNT = 32


def indexed_weight(source):
    """Estimate sparse index storage, excluding separately bounded caches."""
    return (sys.getsizeof(source) + sys.getsizeof(source.offsets)
            + sys.getsizeof(source._checkpoints) + sys.getsizeof(source._checkpoints.values))


def indexed(path, stamp):
    """Share an in-flight source scan without serializing unrelated files."""
    global _indexed_bytes
    key = (path, stamp)
    with _indexed_lock:
        cached = _indexed_sources.get(key)
        if cached is not None:
            _indexed_sources.move_to_end(key)
            return cached[0]
        future = _indexed_builds.get(key)
        owner = future is None
        if owner:
            future = _indexed_builds[key] = Future()
    if not owner:
        return future.result()
    try:
        with _indexed_build_slots:
            result = Source(path, stamp)
            weight = indexed_weight(result)
    except BaseException as error:
        with _indexed_lock:
            _indexed_builds.pop(key, None)
            future.set_exception(error)
        raise
    with _indexed_lock:
        if weight <= INDEXED_CACHE_BYTES:
            _indexed_sources[key] = (result, weight)
            _indexed_bytes += weight
            while (_indexed_bytes > INDEXED_CACHE_BYTES
                   or len(_indexed_sources) > INDEXED_CACHE_COUNT):
                _, (_, removed) = _indexed_sources.popitem(last=False)
                _indexed_bytes -= removed
        _indexed_builds.pop(key, None)
        future.set_result(result)
    return result


def open_source(path):
    return indexed(path, version(path.stat()))


def cache_dir(project):
    """Use a private per-project cache outside untrusted worktrees."""
    from pathlib import Path
    base = Path(os.environ.get("LOCALAPPDATA", Path.home() / ".cache"))
    from worktree_identity import cache_key
    key = cache_key(project)
    directory = base / "sael" / "indices" / key
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    return directory


def recover_offset_index(project, apply=False):
    """Inspect or quarantine a corrupt generated offset database.

    Stop Workbench processes for this project before applying recovery.
    Source files and other cache databases are never modified.
    """
    import sqlite3
    import uuid
    from contextlib import closing
    path = cache_dir(project).resolve() / "offsets-v1.sqlite"
    result = dict(path=str(path), status="missing", applied=False)
    if path.is_symlink():
        raise ValueError("Offset index must not be a symbolic link")
    if not path.exists():
        return result
    sidecars = [Path(str(path) + suffix) for suffix in ("-journal", "-wal", "-shm")]
    if any(p.exists() for p in sidecars):
        if apply:
            raise ValueError("Index has active journal files; stop Workbench before recovery")
        result["status"] = "in_use"
        return result
    stamp = version(path.stat())
    try:
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=0)) as db:
            checks = [row[0] for row in db.execute("PRAGMA quick_check")]
        corrupt = checks != ["ok"]
    except sqlite3.DatabaseError as exc:
        # Lock and permission errors must never be treated as corruption.
        if str(exc).lower() not in ("file is not a database", "database disk image is malformed"):
            raise
        corrupt = True
    result["status"] = "corrupt" if corrupt else "healthy"
    if not corrupt or not apply:
        return result
    if version(path.stat()) != stamp or any(p.exists() for p in sidecars):
        raise ValueError("Index changed or has active journal files; stop Workbench before recovery")
    destination = path.with_name(path.name + ".corrupt-" + uuid.uuid4().hex)
    path.rename(destination)
    result.update(applied=True, quarantine=str(destination))
    return result


def _verified_source(path, stamp, previous, cancel_event):
    """Share simultaneous verification of the same immutable source version."""
    from concurrent.futures import Future, TimeoutError
    key = (path, stamp, previous.hash if previous and previous.path == path and previous.stamp == stamp else None)
    while True:
        if cancel_event.is_set():
            raise IndexCancelled("source indexing canceled")
        with _verification_lock:
            future = _verification_builds.get(key)
            owner = future is None
            if owner:
                future = _verification_builds[key] = Future()
        if owner:
            try:
                result = _build_verified_source(path, stamp, previous, cancel_event)
            except BaseException as error:
                with _verification_lock:
                    _verification_builds.pop(key, None)
                    future.set_exception(error)
                raise
            with _verification_lock:
                _verification_builds.pop(key, None)
                future.set_result(result)
            return result
        try:
            result = future.result(timeout=.05)
        except TimeoutError:
            if future.done():
                raise
            continue
        except IndexCancelled:
            # The owner stopped. A live caller may still need the result.
            continue
        if cancel_event.is_set():
            raise IndexCancelled("source indexing canceled")
        with path.open("rb") as stream:
            result.check(stream)
        return result


def _build_verified_source(path, stamp, previous, cancel_event):
    """Verify raw bytes before reusing an immutable sparse line index."""
    if previous is not None and previous.path == path and previous.stamp == stamp:
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            previous.check(stream)
            while chunk := stream.read(LIMIT):
                if cancel_event.is_set():
                    raise IndexCancelled("source indexing canceled")
                digest.update(chunk)
            previous.check(stream)
        if digest.hexdigest() == previous.hash:
            return previous
    return Source(path, stamp, cancel_event)


def _rejection_checksum(stamp, digest, reason):
    return hashlib.sha256(OFFSET_CHECKSUM_VERSION +
        (stamp + "\0" + digest + "\0" + reason).encode("ascii")).hexdigest()


def _offset_batches(db, items, skip=lambda key: False):
    """Read sparse indices in bounded batches to avoid one SQL call per file."""
    from itertools import islice
    iterator = iter(items)
    while batch := list(islice(iterator, 128)):
        names = list(dict.fromkeys(str(path) for key, path in batch if not skip(key)))
        by_path = {}
        rejections = {}
        if names:
            placeholders = ",".join("?" for _ in names)
            rejections = dict((row[0], row[1:]) for row in db.execute(
                "SELECT path,stamp,digest,reason,checksum FROM rejected_sources WHERE path IN ("
                + placeholders + ")", names))
            sizes = dict(db.execute("SELECT path,length(data) FROM offsets WHERE path IN ("
                                    + placeholders + ")", names))
            groups, group, size = [], [], 0
            # Match input order so a group is normally fetched only once.
            for name in names:
                if name not in sizes:
                    continue
                length = sizes[name]
                if group and size + length > 4 * LIMIT:
                    groups.append(group)
                    group, size = [], 0
                group.append(name)
                size += length
            if group:
                groups.append(group)
            # Keep only one group of blobs alive at a time.
        else:
            groups = []
        # Yield in input order while loading each blob group only when needed.
        group_for = {name: i for i, group in enumerate(groups) for name in group}
        loaded = None
        for key, path in batch:
            name = str(path)
            index = None if skip(key) else group_for.get(name)
            if index is not None and index != loaded:
                by_path.clear()
                group = groups[index]
                rows = db.execute(
                    "SELECT path,stamp,digest,lines,data,checksum FROM offsets WHERE path IN ("
                    + ",".join("?" for _ in group) + ")", group)
                by_path.update((row[0], row[1:]) for row in rows)
                loaded = index
            yield (key, path, None if skip(key) else by_path.get(name),
                   None if skip(key) else rejections.get(name))


def index_files(paths, project, *, full=False, cache=None, workers=4, cancel_event=None,
                previous=None, verify=False, progress=None, source_errors=None):
    """Reuse unchanged offsets with bounded parse concurrency and atomic batch writes."""
    import sqlite3
    from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
    from contextlib import closing

    cancel_event = cancel_event or threading.Event()

    def check_cancelled():
        if cancel_event.is_set():
            raise IndexCancelled("source indexing canceled")

    directory = cache or cache_dir(project)
    database = directory / "offsets-v1.sqlite"
    with closing(sqlite3.connect(database, timeout=15)) as db:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("""CREATE TABLE IF NOT EXISTS offsets(
            path TEXT PRIMARY KEY, stamp TEXT, digest TEXT, lines INTEGER,
            data BLOB, checksum TEXT)""")
        db.execute("""CREATE TABLE IF NOT EXISTS rejected_sources(
            path TEXT PRIMARY KEY, stamp TEXT, digest TEXT, reason TEXT, checksum TEXT)""")
        result, missing = {}, {}
        owners, aliases, cached, stamps, rejected = {}, {}, {}, {}, {}
        stale_rejections, reused_rejections = set(), set()
        skip = lambda key: bool(verify and previous and key in previous)
        entries = ((key, path, None, None) for key, path in paths.items()) if full else _offset_batches(db, paths.items(), skip)
        for position, (key, path, stored, rejection) in enumerate(entries):
            if progress and position % 128 == 0:
                progress("sources", len(result) + len(rejected), len(paths))
            check_cancelled()
            # Multiple artifacts may reference the same physical path. Take
            # one initial stamp per path and verify it again before publication.
            stamp = stamps.get(path)
            if stamp is None:
                stamp = stamps[path] = version(path.stat())
            identity = (path, stamp)
            if identity in owners:
                aliases[key] = owners[identity]
                continue
            owners[identity] = key
            if rejection:
                stale_rejections.add(path)
                old_stamp, digest, reason, checksum = rejection
                if (source_errors is not None and not verify and old_stamp == repr(stamp)
                        and isinstance(digest, str) and re.fullmatch(r"[a-f0-9]{64}", digest)
                        and reason in ("newline", "encoding")
                        and _rejection_checksum(old_stamp, digest, reason) == checksum):
                    error = (UnsupportedNewline if reason == "newline" else UnsupportedEncoding)(digest)
                    rejected[key] = dict(message=str(error), hash=digest)
                    reused_rejections.add(key)
                    continue
            row = (stored[1:] if stored and stored[0] == repr(stamp)
                   and not (verify and previous and key in previous) else None)
            if row:
                digest, lines, data, checksum = row
                if (len(digest) == 128 and len(data) == index_size(lines, stamp[2])
                        and hashlib.sha256(OFFSET_CHECKSUM_VERSION + digest.encode() + str(lines).encode() + data).hexdigest() == checksum):
                    src = Source.__new__(Source)
                    src._init_caches()
                    src.path, src.stamp, src.lines = path, stamp, lines
                    src.hash, src.lf_hash = digest[:64], digest[64:]
                    src.unpack_index(data)
                    if verify:
                        # Validate raw bytes in the bounded worker pool before
                        # trusting a persisted index with a matching stat stamp.
                        cached[key] = src
                        missing[key] = path, stamp
                    else:
                        result[key] = src
                    continue
            missing[key] = path, stamp
        from collections import Counter
        alias_counts = Counter(aliases.values())
        completed = (len(result) + len(rejected) + sum(alias_counts[key] for key in result)
                     + sum(alias_counts[key] for key in rejected))
        reported = completed
        if progress:
            progress("sources", completed, len(paths))
        worker_count = max(1, min(workers, 8))
        # A failed worker must stop other large scans before the executor
        # joins them. Keep this internal signal separate from caller cancellation.
        stop_workers = threading.Event()

        class WorkerCancellation:
            def is_set(self):
                return stop_workers.is_set() or cancel_event.is_set()

            def wait(self, timeout=None):
                from time import monotonic
                deadline = None if timeout is None else monotonic() + timeout
                while not self.is_set():
                    remaining = .05 if deadline is None else deadline - monotonic()
                    if remaining <= 0:
                        return False
                    stop_workers.wait(min(.05, remaining))
                return True

        worker_cancel = WorkerCancellation()
        with ThreadPoolExecutor(max_workers=worker_count) as pool:
            pending, work = {}, iter(missing.items())
            exhausted = False
            try:
                while pending or not exhausted:
                    check_cancelled()
                    while len(pending) < worker_count * 2 and not exhausted:
                        check_cancelled()
                        try:
                            key, args = next(work)
                        except StopIteration:
                            exhausted = True
                        else:
                            if verify:
                                prior = cached.get(key) or (previous.get(key) if previous else None)
                                future = pool.submit(_verified_source, *args, prior, worker_cancel)
                            else:
                                future = pool.submit(Source, *args, worker_cancel)
                            pending[future] = key
                    if not pending:
                        break
                    # Wake periodically even if a slow filesystem has not
                    # returned a chunk, so cancellation stops new submissions.
                    done, _ = wait(pending, timeout=.05, return_when=FIRST_COMPLETED)
                    for task in done:
                        check_cancelled()
                        key = pending.pop(task)
                        try:
                            result[key] = task.result()
                        except UnsupportedSource as exc:
                            if source_errors is None:
                                raise
                            rejected[key] = dict(message=str(exc), hash=exc.digest)
                            stale_rejections.add(paths[key])
                        completed += 1 + alias_counts[key]
                    if progress and (completed - reported >= 128 or completed == len(paths) and completed != reported):
                        progress("sources", completed, len(paths))
                        reported = completed
            except BaseException:
                stop_workers.set()
                for task in pending:
                    task.cancel()
                raise
        check_cancelled()
        for key, owner in aliases.items():
            if owner in rejected:
                rejected[key] = rejected[owner]
            else:
                result[key] = result[owner]
        if source_errors is not None:
            source_errors.update({key: dict(error, stamp=stamps[paths[key]])
                                  for key, error in rejected.items()})
        with db:
            written = set()
            if full:
                db.execute("DELETE FROM rejected_sources")
            for (path, stamp), key in owners.items():
                if key in rejected:
                    if version(path.stat()) != stamp:
                        raise Changed
                    error = rejected[key]
                    if key not in reused_rejections:
                        db.execute("DELETE FROM offsets WHERE path=?", (str(path),))
                        reason = "newline" if error["message"].startswith("Unsupported standalone CR") else "encoding"
                        checksum = _rejection_checksum(repr(stamp), error["hash"], reason)
                        db.execute("INSERT OR REPLACE INTO rejected_sources VALUES(?,?,?,?,?)",
                                   (str(path), repr(stamp), error["hash"], reason, checksum))
                elif path in stale_rejections:
                    db.execute("DELETE FROM rejected_sources WHERE path=?", (str(path),))
            for key, src in result.items():
                check_cancelled()
                if src.path in written:
                    continue
                if version(src.path.stat()) != src.stamp:
                    raise Changed
                written.add(src.path)
                if key in missing and not (verify and previous and src is previous.get(key)):
                    data = src.pack_index()
                    digest = src.hash + src.lf_hash
                    checksum = hashlib.sha256(OFFSET_CHECKSUM_VERSION + digest.encode() + str(src.lines).encode() + data).hexdigest()
                    db.execute("INSERT OR REPLACE INTO offsets VALUES(?,?,?,?,?,?)",
                               (str(src.path), repr(src.stamp), digest, src.lines, data, checksum))
        return {key: result[key] for key in paths if key in result}
