"""Bounded equivalent of resolver.resolve(search=True) for single-line ranges.

Unsupported ranges and oversized batches are left to the normal resolver.
The caller must retain the original snapshot and stale-artifact diagnostics.
"""
from collections import deque
from hashlib import sha256
import re

from sael.core import resolver
from sael.source import source_index


def _unknown_single_line(source, anchors, cancel_event):
    """Search every possible column for hash-only ranges in one bounded pass."""
    widths, hits = {}, {}
    for anchor in anchors:
        span = anchor['snapshot']['span']
        width = span['endColumn'] - span['startColumn']
        if not 1 <= width <= 4096:
            continue
        widths.setdefault(width, {}).setdefault(anchor['locator']['textHash'], []).append(anchor['id'])
        hits[anchor['id']] = []
    if not widths:
        return {}
    sv = source.path.suffix.lower() in ('.sv', '.svh')
    in_comment = continuation = False
    work = hashed = 0
    def lines():
        with source.path.open('rb') as stream:
            source.check(stream)
            for line in range(1, source.lines + 1):
                raw = stream.readline(source_index.LIMIT + 1)
                if len(raw) > source_index.LIMIT:
                    raise resolver._AnchorWindowLimit('Anchor window exceeds 1 MiB')
                yield line, raw.removesuffix(b'\n').removesuffix(b'\r').decode('utf8')
            source.check(stream)

    for line, raw in lines():
        if cancel_event is not None and cancel_event.is_set():
            raise source_index.IndexCancelled('Anchor relocation canceled')
        code, directive_start = raw, None
        if sv:
            code, in_comment = resolver._code(raw, in_comment)
            directive = bool(resolver._directive.match(code))
            previous = continuation
            continuation = (directive or previous) and raw.rstrip().endswith('\\')
            if previous:
                continue
            if directive:
                directive_start = len(raw) - len(raw.lstrip())
        for width, digests in widths.items():
            for start in range(max(0, len(raw) - width + 1)):
                work += 1
                if work > 250000 or hashed > 16 * 1024 * 1024:
                    # Do not launch a separate full-file scan for every
                    # anchor after the shared search budget is exhausted.
                    return {aid: resolver._result('unsupported') for aid in hits}
                if directive_start is not None and start not in (0, directive_start):
                    continue
                fragment = raw[start:start + width]
                if sv:
                    left, right = len(fragment) - len(fragment.lstrip()), len(fragment.rstrip())
                    if (left >= right or code[start + left] != raw[start + left] or
                            not resolver._identifier_boundary(code, start + left, start + right)):
                        continue
                hashed += width
                ids = digests.get(sha256(fragment.encode()).hexdigest(), ())
                for aid in ids:
                    if len(hits[aid]) < 2:
                        hits[aid].append(resolver._span(line, start + 1, line, start + width + 1))
    return {aid: resolver._result('ambiguous' if len(found) > 1 else 'resolved' if found else 'missing', found)
            for aid, found in hits.items()}


def search_single_line(source, anchors, cancel_event=None):
    """Return results for supported anchors, or {} when a budget is exceeded.

    Known text uses exact substring matching, including the SV code mask.
    Without known text the legacy resolver hashes the original column range
    on each line. Both cases retain at most two matches, as resolve does.
    """
    # Source is streamed one bounded line at a time. File size alone must not
    # force one full-file scan per anchor; the work budgets below still apply.
    if len(anchors) > 4096:
        return {}
    with resolver._lock:
        unknown_anchors = [a for a in anchors if not resolver._known.get(a['locator']['textHash'])]
    if unknown_anchors:
        unknown_ids = {a['id'] for a in unknown_anchors}
        try:
            results = _unknown_single_line(source, [a for a in unknown_anchors
                if a['locator']['type'] == 'range' and a['snapshot']['span']['startLine'] ==
                   a['snapshot']['span']['endLine'] and a['snapshot']['span']['startLine'] >= 1
                   and a['snapshot']['span']['startColumn'] >= 1
                   and a['snapshot']['span']['endColumn'] > a['snapshot']['span']['startColumn']
                   and a['snapshot']['contentHash'] not in (source.hash, source.lf_hash)],
                cancel_event)
        except resolver._AnchorWindowLimit:
            results = {}
        known_anchors = [a for a in anchors if a['id'] not in unknown_ids]
        if known_anchors:
            results.update(search_single_line(source, known_anchors, cancel_event))
        return results
    sv = source.path.suffix.lower() in ('.sv', '.svh')
    known, unknown, entries, labels = {}, {}, {}, set()
    total = 0
    with resolver._lock:
        remembered = {a['locator']['textHash']: resolver._known.get(a['locator']['textHash'])
                      for a in anchors}
    for i, anchor in enumerate(anchors):
        if i % 256 == 0 and cancel_event is not None and cancel_event.is_set():
            raise source_index.IndexCancelled('Anchor relocation canceled')
        span = anchor['snapshot']['span']
        if (anchor['locator']['type'] != 'range' or span['startLine'] != span['endLine']
                or span['startLine'] < 1 or span['startColumn'] < 1
                or span['endColumn'] <= span['startColumn']
                or anchor['snapshot']['contentHash'] in (source.hash, source.lf_hash)):
            continue
        digest = anchor['locator']['textHash']
        old = remembered[digest]
        # A hash at the original column cannot rule out a second occurrence
        # at another column. Let the exhaustive bounded resolver handle it.
        if not old:
            continue
        label = resolver._sv.match(old) if sv and old else None
        label = label[0] if label else None
        if label:
            labels.add(label)
        if old:
            if '\n' in old:
                continue
            if old not in known:
                total += len(old)
                known[old] = []
            known[old].append(anchor['id'])
        else:
            key = (span['startColumn'], span['endColumn'])
            unknown.setdefault(key, {}).setdefault(digest, []).append(anchor['id'])
        entries[anchor['id']] = (span['startLine'], label)
    hash_bytes = source.lines * sum(min(4 * (right - left), source.stamp[2]) for left, right in unknown)
    if (total > 262144 or (len(unknown) > 1 and
            (source.lines * len(unknown) > 2_000_000 or hash_bytes > 512 * 1024 * 1024))):
        # Separate column geometries instead of abandoning the entire batch.
        # A single geometry can be streamed with constant working memory.
        buckets = {}
        for anchor in anchors:
            if anchor["id"] not in entries:
                continue
            span = anchor["snapshot"]["span"]
            key = (None if remembered[anchor["locator"]["textHash"]] else
                   (span["startColumn"], span["endColumn"]))
            buckets.setdefault(key, []).append(anchor)
        if len(buckets) == 1:
            members = next(iter(buckets.values()))
            if len(members) < 2:
                return {}
            middle = len(members) // 2
            partitions = (members[:middle], members[middle:])
        else:
            partitions = buckets.values()
        results = {}
        for members in partitions:
            results.update(search_single_line(source, members, cancel_event))
        return results
    if not entries:
        return {}

    # Aho–Corasick, with terminal links instead of copied suffix lists.
    edges, fail, terminal, nearest = [{}], [0], [None], [0]
    for index, needle in enumerate(known):
        if index % 256 == 0 and cancel_event is not None and cancel_event.is_set():
            raise source_index.IndexCancelled('Anchor relocation canceled')
        node = 0
        for char in needle:
            child = edges[node].get(char)
            if child is None:
                child = len(edges)
                edges[node][char] = child
                edges.append({}); fail.append(0); terminal.append(None); nearest.append(0)
            node = child
        terminal[node] = needle
    queue = deque(edges[0].values())
    for node in queue:
        nearest[node] = node if terminal[node] is not None else 0
    while queue:
        node = queue.popleft()
        for char, child in edges[node].items():
            queue.append(child)
            fallback = fail[node]
            while fallback and char not in edges[fallback]:
                fallback = fail[fallback]
            fail[child] = edges[fallback].get(char, 0)
            nearest[child] = child if terminal[child] is not None else nearest[fail[child]]
    starts = re.compile('[' + re.escape(''.join(edges[0])) + ']') if known else None
    # Identical searches share their two results even when thousands of
    # anchors refer to the same text.
    matches = {}
    for ids in list(known.values()) + [ids for group in unknown.values() for ids in group.values()]:
        hits = []
        for aid in ids:
            matches[aid] = hits
    nonempty_lines, changed_labels = set(), set()
    wanted_lines = {line for line, label in entries.values() if not label}
    label_tokens = set(labels)
    # Match all lexical labels in one pass over each code line. Longest-first
    # preserves labels that are prefixes of another label via the prefix check.
    label_pattern = (re.compile("(?=(" + "|".join(re.escape(label) for label in
                     sorted(labels, key=len, reverse=True)) + "))") if labels else None)
    outputs = label_work = 0
    in_comment = continuation = False
    with source.path.open('rb') as stream:
        source.check(stream)
        for line in range(1, source.lines + 1):
            if line % 256 == 1 and cancel_event is not None and cancel_event.is_set():
                raise source_index.IndexCancelled('Anchor relocation canceled')
            raw = stream.readline(source_index.LIMIT + 1)
            if len(raw) > source_index.LIMIT:
                raise ValueError('Anchor window exceeds 1 MiB')
            original = raw.removesuffix(b'\n').removesuffix(b'\r').decode('utf8')
            code, in_comment = resolver._code(original, in_comment) if sv else (original, False)
            directive = resolver._directive.match(code) if sv else None
            previous_continuation = continuation
            directive_line = bool(directive) or previous_continuation
            continuation = directive_line and original.rstrip().endswith('\\')
            if line in wanted_lines and code.strip():
                nonempty_lines.add(line)
            if label_tokens:
                for match in label_pattern.finditer(code):
                    value = match[1]
                    label_work += len(value)
                    if label_work > 2_000_000:
                        source.check(stream)
                        return {}
                    found = {value[:n] for n in range(1, len(value) + 1)
                             if value[:n] in label_tokens}
                    changed_labels.update(found)
                    label_tokens.difference_update(found)
                    if not label_tokens:
                        break
            for (left, right), by_digest in unknown.items():
                span = dict(startColumn=left, endColumn=right)
                text = resolver._extract([original], span)
                if not text:
                    continue
                ids = by_digest.get(sha256(text.encode()).hexdigest(), ())
                if not ids:
                    continue
                first_text = original[left - 1:]
                offset = len(first_text) - len(first_text.lstrip())
                column = left - 1 + offset
                if sv and (not code.strip() or first_text.strip() and
                           code[column:column + 1] != first_text[offset:offset + 1]):
                    continue
                hits = matches[ids[0]]
                if len(hits) < 2:
                    hits.append(resolver._span(line, left, line, right))
            if not starts:
                continue
            node = pos = 0
            while pos < len(original):
                if pos % 65536 == 0 and cancel_event is not None and cancel_event.is_set():
                    raise source_index.IndexCancelled('Anchor relocation canceled')
                if node == 0:
                    start = starts.search(original, pos)
                    if not start:
                        break
                    pos = start.start()
                char = original[pos]
                while node and char not in edges[node]:
                    node = fail[node]
                node = edges[node].get(char, 0)
                pos += 1
                output = nearest[node]
                while output:
                    outputs += 1
                    if outputs > 2_000_000:
                        source.check(stream)
                        return {}
                    needle = terminal[output]
                    start = pos - len(needle)
                    token = len(needle) - len(needle.lstrip())
                    needle_directive = resolver._directive.match(needle) if sv else None
                    allowed_directive = (not directive_line or bool(directive and not previous_continuation
                                         and needle_directive and directive[1] == needle_directive[1]))
                    if allowed_directive and (not sv or (token < len(needle) and code[start + token:start + token + 1] == needle[token:token + 1]
                                  and resolver._identifier_boundary(code, start + token, start + len(needle.rstrip())))):
                        hits = matches[known[needle][0]]
                        if len(hits) < 2:
                            hits.append(resolver._span(line, start + 1, line, pos + 1))
                    output = nearest[fail[output]]
        source.check(stream)
    return {aid: resolver._result('ambiguous' if len(found) > 1 else 'resolved' if found else
                                  'changed' if (label in changed_labels if label else line0 in nonempty_lines)
                                  else 'missing', found)
            for aid, (line0, label) in entries.items() for found in [matches[aid]]}

def search_multiline_hashes(source, anchors, cancel_event=None):
    """Resolve bounded multiline hash-only anchors in shared window scans.

    Remembered text uses the normal resolver because it can move columns.
    Unsupported or expensive groups are left to the caller's fallback.
    """
    if len(anchors) > 4096:
        return {}
    groups = {}
    with resolver._lock:
        known = set(resolver._known)
    for anchor in anchors:
        span = anchor["snapshot"]["span"]
        count = span["endLine"] - span["startLine"] + 1
        if (anchor["locator"]["type"] != "range" or not 2 <= count <= source_index.PAGE
                or span["startLine"] < 1 or span["startColumn"] < 1
                or span["endColumn"] < 1 or anchor["locator"]["textHash"] in known
                or anchor["snapshot"]["contentHash"] in (source.hash, source.lf_hash)):
            continue
        key = (count, span["startColumn"], span["endColumn"])
        groups.setdefault(key, []).append(anchor)
    counts = {key[0] for key in groups}
    if (not groups or len(counts) > 8 or source.lines * len(groups) > 2_000_000
            or source.stamp[2] * len(counts) > 512 * 1024 * 1024
            or (max(counts) > 32 and source.stamp[2] * sum(key[0] for key in groups) > 512 * 1024 * 1024)):
        return {}
    sv = source.path.suffix.lower() in (".sv", ".svh")
    results = {}
    for count in counts:
        by_span = {}
        changed = set()
        matches = {}
        for (length, left, right), members in groups.items():
            if length != count:
                continue
            by_span[left, right] = members
            for anchor in members:
                matches[anchor["id"]] = []
        by_digest = {}
        wanted = set()
        for (left, right), members in by_span.items():
            index = by_digest[left, right] = {}
            for anchor in members:
                index.setdefault(anchor["locator"]["textHash"], []).append(anchor["id"])
                wanted.add(anchor["snapshot"]["span"]["startLine"])
        in_comment = False
        for line, rows in resolver._windows(source, count):
            if line % 256 == 1 and cancel_event is not None and cancel_event.is_set():
                raise source_index.IndexCancelled("Anchor relocation canceled")
            code, in_comment = resolver._code(rows[0], in_comment) if sv else (rows[0], False)
            if line in wanted and code.strip():
                changed.add(line)
            if sv and not code.strip():
                continue
            for (left, right), index in by_digest.items():
                span = dict(startColumn=left, endColumn=right)
                value = resolver._extract(rows, span)
                if not value:
                    continue
                ids = index.get(sha256(value.encode()).hexdigest(), ())
                if not ids:
                    continue
                first_text = rows[0][left - 1:]
                offset = len(first_text) - len(first_text.lstrip())
                column = left - 1 + offset
                if sv and first_text.strip() and code[column:column + 1] != first_text[offset:offset + 1]:
                    continue
                for aid in ids:
                    if len(matches[aid]) < 2:
                        matches[aid].append(resolver._span(line, left, line + count - 1, right))
        for members in by_span.values():
            for anchor in members:
                aid = anchor["id"]
                found = matches[aid]
                status = ("ambiguous" if len(found) > 1 else "resolved" if found else
                          "changed" if anchor["snapshot"]["span"]["startLine"] in changed else "missing")
                # Hash-only searches at the old column cannot establish
                # uniqueness or absence at other columns. Fall back unless
                # two occurrences already prove ambiguity.
                if len(found) > 1:
                    results[aid] = resolver._result(status, found)
    return results

def search_multiline_text(source, anchors, cancel_event=None):
    """Share scans for remembered multiline anchors, preserving resolver semantics."""
    if len(anchors) > 4096:
        return {}
    groups = {}
    with resolver._lock:
        remembered = {a["locator"]["textHash"]: resolver._known.get(a["locator"]["textHash"])
                      for a in anchors}
    for anchor in anchors:
        span = anchor["snapshot"]["span"]
        count = span["endLine"] - span["startLine"] + 1
        old = remembered[anchor["locator"]["textHash"]]
        if (anchor["locator"]["type"] != "range" or not 2 <= count <= source_index.PAGE or not old
                or old.count("\n") != count - 1 or span["startLine"] < 1
                or anchor["snapshot"]["contentHash"] in (source.hash, source.lf_hash)):
            continue
        groups.setdefault(count, {}).setdefault(old, []).append(anchor)
    if (not groups or len(groups) > 8 or source.stamp[2] * len(groups) > 512 * 1024 * 1024
            or sum(len(old) for group in groups.values() for old in group) > 262144):
        return {}
    sv = source.path.suffix.lower() in (".sv", ".svh")
    results = {}
    work = 0
    for count, patterns in groups.items():
        parts = {old: old.split("\n") for old in patterns}
        labels = {old: (match[0] if sv and (match := resolver._sv.match(old)) else None)
                  for old in patterns}
        label_tokens = {label for label in labels.values() if label}
        label_pattern = (re.compile("(?=(" + "|".join(re.escape(label) for label in
                         sorted(label_tokens, key=len, reverse=True)) + "))") if label_tokens else None)
        # A reversed trie finds all first-line suffixes, including an empty suffix.
        edges, terminal = [{}], [[]]
        for old, lines in parts.items():
            node = 0
            for char in reversed(lines[0]):
                child = edges[node].get(char)
                if child is None:
                    child = len(edges)
                    edges[node][char] = child
                    edges.append({})
                    terminal.append([])
                node = child
            terminal[node].append(old)
        hits = {old: [] for old in patterns}
        invalid = {old: set() for old in patterns}
        original_lines = {old: {a["snapshot"]["span"]["startLine"] for a in members}
                          for old, members in patterns.items()}
        changed = set()
        wanted = {a["snapshot"]["span"]["startLine"] for old, members in patterns.items()
                  if not labels[old] for a in members}
        in_comment = continuation = False
        for line, rows in resolver._windows(source, count):
            if line % 256 == 1 and cancel_event is not None and cancel_event.is_set():
                raise source_index.IndexCancelled("Anchor relocation canceled")
            code, in_comment = resolver._code(rows[0], in_comment) if sv else (rows[0], False)
            directive = resolver._directive.match(code) if sv else None
            previous_continuation = continuation
            directive_line = bool(directive) or previous_continuation
            continuation = directive_line and rows[0].rstrip().endswith('\\')
            if line in wanted and code.strip():
                changed.add(line)
            if label_tokens:
                for match in label_pattern.finditer(code):
                    value = match[1]
                    work += len(value)
                    if work > 2_000_000:
                        return {}
                    found = {value[:n] for n in range(1, len(value) + 1) if value[:n] in label_tokens}
                    changed.update(found)
                    label_tokens.difference_update(found)
                    if not label_tokens:
                        break
            node = 0
            candidates = list(terminal[0])
            for char in reversed(rows[0]):
                child = edges[node].get(char)
                if child is None:
                    break
                node = child
                candidates.extend(terminal[node])
            for old in candidates:
                work += 1
                if work > 2_000_000:
                    return {}
                if len(hits[old]) >= 2:
                    continue
                old_directive = resolver._directive.match(old) if sv else None
                if directive_line and not (directive and not previous_continuation and old_directive
                                           and directive[1] == old_directive[1]):
                    continue
                lines = parts[old]
                if not rows[-1].startswith(lines[-1]) or list(rows)[1:-1] != lines[1:-1]:
                    continue
                pos = len(rows[0]) - len(lines[0])
                token = len(lines[0]) - len(lines[0].lstrip())
                if not sv or not lines[0].strip() or code[pos + token:pos + token + 1] == rows[0][pos + token:pos + token + 1]:
                    hits[old].append(resolver._span(line, pos + 1, line + count - 1, len(lines[-1]) + 1))
                elif line in original_lines[old]:
                    invalid[old].add(line)
        for old, members in patterns.items():
            found = hits[old]
            for anchor in members:
                status = ("ambiguous" if len(found) > 1 else "resolved" if found else
                          "changed" if (anchor["snapshot"]["span"]["startLine"] in invalid[old] or
                          (labels[old] in changed if labels[old] else
                           anchor["snapshot"]["span"]["startLine"] in changed)) else "missing")
                results[anchor["id"]] = resolver._result(status, found)
    return results
