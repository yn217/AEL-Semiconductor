"""EXT-146 snapshot fence around the existing incremental L1 RTL analyzer.

The existing adapter owns unit parsing, cache keys and source rebasing. This
session validates the result against full analysis before publishing a current
generation. Downstream stages are invalidated conservatively on input changes.
"""
from copy import deepcopy
from dataclasses import dataclass
from hashlib import sha256
import json
from threading import Lock

import incremental_rtl as engine
from sael.source.source_index import Changed, IndexCancelled


def _digest(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=True).encode()).hexdigest()


def _source_digest(source, cancel=None):
    h = sha256()
    with source.path.open('rb') as stream:
        source.check(stream)
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            if cancel is not None and cancel.is_set():
                raise IndexCancelled('RTL digest canceled')
            h.update(chunk)
        source.check(stream)
    return h.hexdigest()


@dataclass(frozen=True)
class Ticket:
    generation: int
    snapshot: str
    context_digest: str
    source_digest: str


class IncrementalRtlSession:
    """One project/profile source stream. Tickets reject late or changed input.

    context must bind projectId, profileId, compileManifestDigest and any other
    relevant frontend settings. No snapshot is published on a partial parse.
    """
    def __init__(self, max_units=10000, max_bytes=64 * 1024**2):
        # Validate limits immediately, including before the first analysis.
        engine.UnitCache(max_units, max_bytes)
        self._max_units = max_units
        self._max_bytes = max_bytes
        self._lock = Lock()
        self._analysis_lock = Lock()
        self._ticket = None
        self._current = None
        self._previous = None
        self._cache = None
        self._cache_context = None
        self._disabled = set()
        self._identity = None

    def begin(self, source, snapshot, context, *, cancel=None):
        if (not isinstance(snapshot, str) or not snapshot or not isinstance(context, dict) or
                any(not isinstance(context.get(k), str) or not context[k] for k in
                    ('projectId', 'profileId', 'sourceRef', 'compileManifestDigest'))):
            raise ValueError('Pinned snapshot, project, profile and compilation manifest required')
        raw = _source_digest(source, cancel)
        ctx = _digest([context, engine._IMPLEMENTATION, engine._adapter_version()])
        with self._lock:
            identity = (context['projectId'], context['profileId'], context['sourceRef'])
            if self._identity is not None and identity != self._identity:
                raise ValueError('A separate session is required for a different source or profile')
            self._identity = identity
            generation = self._ticket.generation + 1 if self._ticket else 1
            ticket = Ticket(generation, snapshot, ctx, raw)
            if self._current is not None:
                self._previous, self._current = self._current, None
            self._ticket = ticket
        return ticket

    def run(self, ticket, source, *, cancel=None):
        with self._lock:
            if ticket != self._ticket:
                return dict(status='stale', published=False)
        try:
            if _source_digest(source, cancel) != ticket.source_digest:
                return dict(status='stale', published=False)
            with self._analysis_lock:
                if self._cache_context != ticket.context_digest:
                    self._cache = engine.UnitCache(self._max_units, self._max_bytes)
                    self._cache_context = ticket.context_digest
                cache = None if ticket.context_digest in self._disabled else self._cache
                incremental = engine.analyze(source, cache, cancel=cancel)
                full = engine.analyze(source, cancel=cancel) if cache is not None else incremental
                compared = cache is not None
                equivalent = not compared or engine.projection(incremental) == engine.projection(full)
                if not equivalent:
                    self._disabled.add(ticket.context_digest)
                    self._cache = engine.UnitCache(self._max_units, self._max_bytes)
                chosen = incremental if equivalent else full
            if _source_digest(source, cancel) != ticket.source_digest:
                return dict(status='stale', published=False)
        except Changed:
            return dict(status='stale', published=False)
        except IndexCancelled:
            return dict(status='canceled', published=False)
        except OSError:
            return dict(status='stale', published=False)
        except ValueError as exc:
            return dict(status='unsupported', published=False, reason=str(exc))
        if cancel is not None and cancel.is_set():
            return dict(status='canceled', published=False)
        complete = bool(chosen['units']) and all(u['ok'] and not u['diagnostics'] and not u['truncated']
                                                 for u in chosen['units'])
        with self._lock:
            if ticket != self._ticket:
                return dict(status='stale', published=False)
            previous = self._previous
            changed = previous is None or previous['ticket'].source_digest != ticket.source_digest or (
                previous['ticket'].context_digest != ticket.context_digest or previous['ticket'].snapshot != ticket.snapshot)
            result = dict(status=('fallback_full' if not equivalent or not compared else 'ready') if complete else 'partial',
                published=complete, snapshot=ticket.snapshot, generation=ticket.generation,
                sourceDigest=ticket.source_digest, contextDigest=ticket.context_digest,
                fullComparison=('not_run_disabled' if not compared else 'equal' if equivalent else 'mismatch'),
                analysis=deepcopy(chosen),
                invalidatedStages=['source_map', 'resolve', 'elaborate', 'graph', 'checks', 'evidence'] if changed else [],
                previousSnapshot=previous['ticket'].snapshot if previous else None)
            if complete:
                self._current = dict(ticket=ticket, result=deepcopy(result))
            return result

    def current(self):
        """Return a detached current-generation result, or None while updating."""
        with self._lock:
            return deepcopy(self._current['result']) if self._current else None
