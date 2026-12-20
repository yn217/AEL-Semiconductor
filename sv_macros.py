"""Bounded lexical navigation for literal SV macro names. No expansion or I/O includes."""
from functools import lru_cache
import re

NAME = rb'[A-Za-z_][A-Za-z0-9_$]*'
TOKENS = re.compile(rb'//[^\r\n]*|/\*|"|\\[^\s]+|`(?:' + NAME + rb')?')
MAX_BYTES = 32 * 1024**2
MAX_PROFILE_BYTES = 64 * 1024**2
MAX_OCCURRENCES = 100_000


@lru_cache(maxsize=8)
def scan(source):
    """Return original definition/call spans; conditional definitions stay uncertain."""
    if source.stamp[2] > MAX_BYTES:
        raise ValueError('Macro source exceeds navigation budget')
    definitions, calls, invalid = {}, {}, set()
    block = string = escape = continuation = False
    depth = count = 0
    with source.path.open('rb') as stream:
        source.check(stream)
        line = 0
        while raw := stream.readline(65537):
            line += 1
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
                    count += 1
                    if count > MAX_OCCURRENCES:
                        raise ValueError('Macro occurrence budget exceeded')
                    name = token[1:].decode('ascii')
                    if name in ('ifdef', 'ifndef'):
                        depth += 1
                    elif name == 'endif':
                        depth = max(0, depth - 1)
                    elif name in ('else', 'elsif'):
                        pass
                    elif name in ('define', 'undef'):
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
                    elif name == 'undefineall':
                        raise ValueError('Macro scope reset is unsupported')
                    else:
                        col = len(raw[:match.start()].decode('utf8')) + 1
                        calls.setdefault(line, []).append((col, name))
            # SV strings may continue across an escaped newline only.
            if string and not escape:
                string = False
            escape = False
        source.check(stream)
    return definitions, calls, frozenset(invalid)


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
    ids = getattr(model, '_macro_source_ids', None)
    if ids is None:
        paths = model.profiles[model.profile].get('orderedSources', [])
        by_path = {}
        for aid, record in model.records.items():
            if aid in model.sources and record.get('artifactKind') in ('rtl', 'sva', 'checker', 'test', 'uvm'):
                by_path.setdefault(record.get('path', '').replace('\\', '/'), []).append(aid)
        ids = tuple(by_path[p.replace('\\', '/')][0] if len(by_path.get(p.replace('\\', '/'), ())) == 1
                    else None for p in paths)
        model._macro_source_ids = ids
    if not ids or None in ids or artifact not in ids or len(set(ids)) != len(ids):
        return True, None
    if len(ids) > 256 or sum(model.sources[aid].stamp[2] for aid in ids) > MAX_PROFILE_BYTES:
        return True, None
    if name in model.profiles[model.profile].get('defines', {}):
        return True, None
    matches = []
    try:
        _, calls, _ = scan(source)
        if (hit.start() + 1, name) not in calls.get(line, []):
            return True, None
        for aid in ids:
            definitions, _, invalid = scan(model.sources[aid])
            if name in invalid:
                return True, None
            matches.extend((aid, pos) for pos in definitions.get(name, []))
    except (ValueError, UnicodeError, OSError):
        return True, None
    if len(matches) != 1:
        return True, None
    aid, (target_line, target_column) = matches[0]
    if ids.index(aid) > ids.index(artifact) or (aid == artifact and target_line > line):
        return True, None
    with model.sources[aid].path.open('rb') as stream:
        model.sources[aid].check(stream)
    return True, dict(kind='macro-source-candidate', name=name, artifactId=aid, hash=model.sources[aid].hash,
                      span=dict(startLine=target_line, startColumn=target_column,
                                endLine=target_line, endColumn=target_column + len(name)))
