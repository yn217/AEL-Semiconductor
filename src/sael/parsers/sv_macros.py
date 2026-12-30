"""Bounded lexical navigation for literal SV macro names. No expansion or I/O includes."""
import re
import posixpath
import sys
from threading import RLock
from source_index import Changed, version
from .sv_unit_cache import DerivedUnitCache

NAME = rb'[A-Za-z_][A-Za-z0-9_$]*'
TOKENS = re.compile(rb'//[^\r\n]*|/\*|"|\\[^\s]+|`(?:' + NAME + rb')?')
MAX_BYTES = 64 * 1024**2
MAX_PROFILE_BYTES = 64 * 1024**2
MAX_DIRECTIVES = 100_000
_summary_lock = RLock()


def _scan_weight(value):
    definitions, calls, invalid, includes = value
    return (sys.getsizeof(calls) + sys.getsizeof(definitions) + sys.getsizeof(invalid)
            + sys.getsizeof(includes) + sum(sys.getsizeof(name) + sys.getsizeof(spans)
              + sum(sys.getsizeof(span) + sum(sys.getsizeof(n) for n in span) for span in spans)
              for name, spans in definitions.items())
            + sum(sys.getsizeof(item) for item in includes)
            + sum(sys.getsizeof(name) for name in invalid))


_scan_cache = DerivedUnitCache(weight=_scan_weight, max_files=8, max_units=64 * 1024**2)


def scan(source):
    cached = _scan_cache.get(source)
    if cached is not None:
        return cached
    result = _scan(source)
    _scan_cache[source] = result
    return result


def _scan(source):
    """Return original definition/call spans; conditional definitions stay uncertain."""
    if source.stamp[2] > MAX_BYTES:
        raise ValueError('Macro source exceeds navigation budget')
    definitions, invalid, includes = {}, set(), []
    # Calls need only a start-position membership test for navigation.
    calls = bytearray((source.stamp[2] + 7) // 8)
    block = string = escape = continuation = False
    depth = count = byte_offset = 0
    with source.path.open('rb') as stream:
        source.check(stream)
        line = 0
        while raw := stream.readline(65537):
            line += 1
            line_start = byte_offset
            byte_offset += len(raw)
            if len(raw) > 65536 and not raw.endswith(b'\n'):
                raise ValueError('Macro source line exceeds navigation budget')
            if continuation:
                continuation = raw.rstrip(b'\r\n').endswith(b'\\')
                continue
            if not block and not string and b'`' not in raw and b'/*' not in raw and b'"' not in raw:
                continue
            pos = 0
            while pos < len(raw):
                if block:
                    end = raw.find(b'*/', pos)
                    if end < 0:
                        break
                    block, pos = False, end + 2
                    continue
                if string:
                    byte = raw[pos]
                    if escape:
                        escape = False
                    elif byte == 92:
                        escape = True
                    elif byte == 34:
                        string = False
                    pos += 1
                    continue
                match = TOKENS.search(raw, pos)
                if not match:
                    break
                token, pos = match[0], match.end()
                if token.startswith(b'//'):
                    break
                if token == b'/*':
                    block = True
                elif token == b'"':
                    string = True
                elif token.startswith(b'`') and len(token) > 1:
                    name = token[1:].decode('ascii')
                    if name in ('ifdef', 'ifndef'):
                        depth += 1
                    elif name == 'endif':
                        depth = max(0, depth - 1)
                    elif name in ('else', 'elsif'):
                        pass
                    elif name in ('define', 'undef'):
                        count += 1
                        if count > MAX_DIRECTIVES:
                            raise ValueError('Macro directive budget exceeded')
                        target = re.match(rb'[ \t]+(' + NAME + rb')', raw[pos:])
                        if target:
                            key = target[1].decode('ascii')
                            if name == 'undef' or depth:
                                invalid.add(key)
                            if name == 'define':
                                col = len(raw[:pos + target.start(1)].decode('utf8')) + 1
                                definitions.setdefault(key, []).append((line, col))
                        continuation = raw.rstrip(b'\r\n').endswith(b'\\')
                        break
                    elif name == 'include':
                        count += 1
                        if count > MAX_DIRECTIVES:
                            raise ValueError('Macro directive budget exceeded')
                        literal = re.fullmatch(rb'[ \t]+"([A-Za-z0-9_./-]+)"[ \t]*(?://[^\r\n]*)?[\r\n]*', raw[pos:])
                        path = literal[1].decode('ascii') if literal else None
                        includes.append((line, path, bool(depth)))
                        break
                    elif name == 'undefineall':
                        raise ValueError('Macro scope reset is unsupported')
                    else:
                        offset = line_start + match.start()
                        calls[offset >> 3] |= 1 << (offset & 7)
            # SV strings may continue across an escaped newline only.
            if string and not escape:
                string = False
            escape = False
        source.check(stream)
    return definitions, calls, frozenset(invalid), tuple(includes)


def definition(model, artifact, line, column):
    """Resolve only unique, unconditional definitions in ordered profile sources."""
    source = model.sources[artifact]
    try:
        raw = source.read(line, 1)[0]
    except (ValueError, IndexError):
        return False, None
    # Avoid scanning the profile for ordinary identifier navigation.
    hit = next((m for m in re.finditer(r'`([A-Za-z_][A-Za-z0-9_$]*)', raw)
                if m.start() <= column - 1 < m.end()), None)
    if not hit:
        return False, None
    name = hit[1]
    expansion = dict(startLine=line, startColumn=hit.start() + 1,
                     endLine=line, endColumn=hit.end() + 1)

    def unresolved(reason):
        return True, dict(kind='macro-unresolved', name=name, reason=reason, expansionSpan=expansion)

    try:
        _, calls, _, _ = scan(source)
        offset = source.byte_offset(line, hit.start() + 1)
        if not calls[offset >> 3] & (1 << (offset & 7)):
            return True, None
        # Prefer actual frontend provenance when this snapshot has been elaborated.
        # Lexical candidates below remain available before a profile run.
        result = getattr(model, 'elaboration_result', None) or {}
        provenance = result.get('macroProvenance')
        if provenance is not None and provenance.get('truncated'):
            # A partial frontend traversal cannot establish a unique origin.
            return unresolved('incomplete-compiler-provenance')
        cached = getattr(model, '_macro_provenance_index', None)
        if provenance is not None and (cached is None or cached[0] is not provenance):
            index = {}
            for token in provenance.get('tokens', ()):
                call, origin = token.get('invocation'), token.get('origin')
                if call:
                    key = (token['name'], call['artifactId'], call['startLine'], call['startColumn'])
                    index.setdefault(key, []).append(origin)
            cached = (provenance, index)
            model._macro_provenance_index = cached
        raw_origins = (cached[1].get((name, artifact, line, hit.start() + 1), ())
                       if provenance is not None and cached else ())
        origins, seen = [], set()
        for origin in raw_origins:
            if origin is None:
                return unresolved('unmapped-compiler-token')
            aid = origin["artifactId"]
            if aid not in model.sources:
                return unresolved("unregistered-origin")
            coordinates = tuple(origin[k] for k in ("startLine", "startColumn", "endLine", "endColumn"))
            if (aid, coordinates) not in seen:
                seen.add((aid, coordinates))
                origins.append(origin)
        if origins:
            # Every returned target must still refer to the indexed source.
            for aid in {origin["artifactId"] for origin in origins}:
                with model.sources[aid].path.open("rb") as stream:
                    model.sources[aid].check(stream)
            if len(origins) > 1:
                return True, dict(kind="macro-expanded-source", name=name,
                                  expansionSpan=expansion, origins=origins)
            first = origins[0]
            aid = first["artifactId"]
            span = {k: v for k, v in first.items() if k != "artifactId"}
            return True, dict(kind="macro-expanded-source", name=name, expansionSpan=expansion,
                              artifactId=aid, hash=model.sources[aid].hash, span=span, origins=origins)
        profile = model.profiles[model.profile]
        if name in profile.get('defines', {}):
            return unresolved('profile-define')
        by_path = getattr(model, '_macro_paths', None)
        if by_path is None:
            by_path = {}
            for aid, record in model.records.items():
                if aid in model.sources and record.get('artifactKind') in ('rtl', 'sva', 'checker', 'test', 'uvm'):
                    path = posixpath.normpath(record.get('path', '').replace(chr(92), '/'))
                    by_path.setdefault(path, []).append(aid)
            model._macro_paths = by_path

        def registered(path):
            ids = by_path.get(posixpath.normpath(path), ())
            if len(ids) != 1:
                raise ValueError('Unresolved or ambiguous registered source')
            return ids[0]

        ordered = [registered(p.replace(chr(92), '/')) for p in profile.get('orderedSources', [])]
        if not ordered or len(set(ordered)) != len(ordered):
            return unresolved('profile-order')
        dirs = [d.replace(chr(92), '/') for d in profile.get('includeDirs', [])]
        matches, calls_seen = [], []
        expansions = total = sequence = 0
        with _summary_lock:
            summaries = getattr(model, '_macro_summaries', None)
            if summaries is None:
                summaries = {}
                model._macro_summaries = summaries

        def summary(aid):
            src = model.sources[aid]
            # A cached summary is usable only for the indexed source version.
            if version(src.path.stat()) != src.stamp:
                raise Changed('Macro source changed')
            with _summary_lock:
                cached = summaries.get(aid)
            if cached is not None:
                return cached
            definitions, _, invalid, includes = scan(src)
            cached = definitions, invalid, includes
            with _summary_lock:
                if len(summaries) >= 256 or sum(model.sources[k].stamp[2] for k in summaries) + src.stamp[2] > MAX_PROFILE_BYTES:
                    summaries.clear()
                summaries[aid] = cached
            return cached

        def visit(aid, ancestors):
            nonlocal expansions, total, sequence
            if aid in ancestors:
                raise ValueError('Include cycle')
            expansions += 1
            total += model.sources[aid].stamp[2]
            if expansions > 256 or total > MAX_PROFILE_BYTES:
                raise ValueError('Macro profile exceeds navigation budget')
            definitions, invalid, includes = summary(aid)
            if name in invalid:
                raise ValueError('Conditional or undefined macro')
            events = [(ln, col, 'define', None) for ln, col in definitions.get(name, [])]
            events.extend((ln, 0, 'include', (path, conditional)) for ln, path, conditional in includes)
            if aid == artifact:
                events.append((line, hit.start() + 1, 'call', None))
            for ln, col, kind, data in sorted(events):
                sequence += 1
                if kind == 'define':
                    matches.append((sequence, aid, (ln, col)))
                elif kind == 'call':
                    calls_seen.append(sequence)
                else:
                    path, conditional = data
                    if conditional or not path or path.startswith('/') or '..' in path.split('/'):
                        raise ValueError('Unsupported include')
                    parent = model.records[aid]['path'].replace(chr(92), '/')
                    candidates = set()
                    for directory in [posixpath.dirname(parent), *dirs]:
                        candidate = posixpath.normpath(posixpath.join(directory, path))
                        candidates.update(by_path.get(candidate, ()))
                    if len(candidates) != 1:
                        raise ValueError('Unresolved or ambiguous include')
                    visit(candidates.pop(), ancestors | {aid})

        for aid in ordered:
            visit(aid, set())
        if len(matches) != 1 or len(calls_seen) != 1 or matches[0][0] >= calls_seen[0]:
            return unresolved('not-unique-or-not-preceding')
        _, aid, (target_line, target_column) = matches[0]
        with model.sources[aid].path.open('rb') as stream:
            model.sources[aid].check(stream)
    except (ValueError, UnicodeError, OSError, KeyError):
        return unresolved('unresolvable')
    return True, dict(kind='macro-source-candidate', name=name, expansionSpan=expansion, artifactId=aid, hash=model.sources[aid].hash,
                      span=dict(startLine=target_line, startColumn=target_column,
                                endLine=target_line, endColumn=target_column + len(name)))
