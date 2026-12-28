"""Bounded structural candidate search over the existing SV syntax index.

This is L1 syntax evidence. It does not establish elaborated connectivity,
semantic equivalence, approval or verification success.
"""
from collections import OrderedDict, defaultdict, deque
from bisect import bisect_left
from concurrent.futures import Future
from heapq import heapify, heappop, heappush, merge, nlargest
from itertools import groupby, islice
import re
from threading import Lock
from time import perf_counter
from rtl_candidate_ranking import rank
from semantic_trace_bundles import role_coverage

ASSIGNMENTS = frozenset(('ContinuousAssign', 'NonblockingAssignmentExpression', 'AssignmentExpression'))
POSTING_BITS = 256
BITMAP_MIN_POSTINGS = 1024
KEYED_STREAM_MIN_POSTINGS = 250_000
_acceptance_cache_lock = Lock()


class AcceptanceSignalIndex:
    """Snapshot-local posting lists for acceptance checks on a signal."""
    def __init__(self, acceptance):
        from spec_expression import parse_expected
        self.nodes = acceptance  # Weight for the bounded snapshot cache.
        self.by_signal = defaultdict(list)
        for ac in acceptance:
            signals = set(ac.get('observables', ()))
            expected = parse_expected(ac['expected'])
            if expected['kind'] == 'observed_equality':
                signals.add(expected['target']['text'])
            for signal in signals:
                self.by_signal[signal].append(ac)

    def page(self, signal, offset=0, limit=8):
        if type(offset) is not int or not 0 <= offset <= 1_000_000 or type(limit) is not int or not 1 <= limit <= 8:
            raise ValueError('Invalid acceptance page')
        matches = self.by_signal.get(signal, ())
        end = offset + limit
        return list(matches[offset:end]), end if end < len(matches) else None


def acceptance_signal_index(model, requirement_id, acceptance):
    from sael.core.module_index_cache import ModuleIndexCache
    with _acceptance_cache_lock:
        cache = getattr(model, '_acceptance_signal_indexes', None)
        if cache is None:
            cache = model._acceptance_signal_indexes = ModuleIndexCache(max_entries=16, max_nodes=100_000)
    return cache.get_or_build(requirement_id, lambda: AcceptanceSignalIndex(acceptance))


def candidate_acceptance_page(acceptance, signal, offset=0, limit=8):
    """Page only the acceptance conditions referring to this write target."""
    from spec_expression import parse_expected
    if type(offset) is not int or not 0 <= offset <= 1_000_000 or type(limit) is not int or not 1 <= limit <= 8:
        raise ValueError("Invalid acceptance page")
    selected, matched = [], 0
    for ac in acceptance:
        if signal not in ac.get("observables", ()):
            expected = parse_expected(ac["expected"])
            if expected["kind"] != "observed_equality" or expected["target"]["text"] != signal:
                continue
        if matched >= offset:
            if len(selected) == limit:
                return selected, offset + limit
            selected.append(ac)
        matched += 1
    return selected, None


def acceptance_bundles(references_by_acceptance, groups, acceptance_ids, limit=8, *,
                       snapshot_id=None, profile_id=None, descriptions=None):
    """Cover explicit signal roles with bounded syntax candidates per acceptance.

    A covered role means a syntax hint exists, never semantic satisfaction.
    Groups are already limited by the caller. No candidate Cartesian product is built.
    """
    if type(limit) is not int or not 1 <= limit <= 20:
        raise ValueError("Invalid bundle limit")
    groups_by_acceptance = defaultdict(list)
    for group in groups:
        if ((snapshot_id is not None and group.get('snapshotId') != snapshot_id)
                or (profile_id is not None and group.get('profileId') != profile_id)):
            continue
        for aid in group["acceptanceIds"]:
            groups_by_acceptance[aid].append(group)
    result = []
    for aid in acceptance_ids:
        required = {(role, symbol) for symbol, ref in references_by_acceptance[aid].items()
                    for role in ref["roles"]}
        limitations = list((descriptions or {}).get(aid, ()))
        if any(not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_$]{0,255}', symbol) for _, symbol in required):
            limitations.append('identifier_not_searchable')
        if any(group.get('truncated') for group in groups_by_acceptance[aid]):
            limitations.append('search_truncated')
        options = {}
        for group in groups_by_acceptance[aid]:
            mode, symbol = group["mode"], group["signal"]
            roles = {(role, symbol) for role in group["signalRoles"]
                     if (role == "condition" and mode in ("read", "control"))
                     or (role in ("observable", "expected") and mode == "write")}
            if not roles:
                continue
            for candidate in group["candidates"]:
                key = (candidate["artifact"], candidate["byteStart"], candidate["byteEnd"])
                if key not in options:
                    options[key] = (candidate, set())
                options[key][1].update(roles)
        missing, selected = set(required), []
        while missing and options and len(selected) < limit:
            key = min(options, key=lambda k: (-len(options[k][1] & missing), k))
            candidate, roles = options.pop(key)
            covered = roles & missing
            if not covered:
                break
            selected.append(dict(artifact=candidate["artifact"], span=candidate["span"],
                                 symbol=candidate["symbol"], roles=sorted(covered)))
            missing.difference_update(covered)
        # Reuse the structural coverage evaluator with local signal IDs. These
        # identifiers describe search hints and are never persisted as atoms.
        present = defaultdict(list)
        for i, item in enumerate(selected):
            for role, symbol in item['roles']:
                present[(symbol, role)].append(i)
        coverage = role_coverage([[(symbol, role) for role, symbol in sorted(required)]], present)
        if missing and len(selected) >= limit:
            limitations.append('bundle_limit')
        if not required:
            limitations.append('no_identified_roles')
        result.append(dict(acceptanceId=aid, candidates=selected, missing=sorted(missing),
                           structuralCoverage=dict(complete=coverage['complete'], required=len(required),
                                                   found=len(required)-len(missing), scope='identified_roles'),
                           limitations=sorted(set(limitations)), evidence="syntax_only"))
    return result


class RtlCandidateIndex:
    def __init__(self, parsed, artifact, snapshot_id, profile_id, module=None):
        self.nodes = parsed.nodes
        self.artifact = artifact
        self.snapshot_id = snapshot_id
        self.profile_id = profile_id
        self.level = parsed.parseLevel
        self.diagnostics = tuple(parsed.diagnostics)
        self.port_widths = {}
        self.signal_widths = {}
        self.widths_complete = True
        if module:
            ports, _ = parsed.module_ports(module)
            declarations = parsed.module_signal_widths.get(module)
            if declarations is None or ports is None:
                self.widths_complete = False
            else:
                self.signal_widths.update(declarations)
            for name, port in (ports or {}).items():
                if port.get("scalarCheckUnsupported"):
                    self.port_widths[name] = None
                    continue
                bounds = port["widthRange"]
                if bounds is not None:
                    # Parameterized ranges depend on elaboration overrides.
                    constant = all(part.strip().lstrip("+-").isdigit() for part in bounds)
                    self.port_widths[name] = port["width"] if constant else None
                else:
                    self.port_widths[name] = port["width"]
            for name, width in self.port_widths.items():
                self.signal_widths[name] = None if name in self.signal_widths else width

        self.by_symbol = defaultdict(dict)
        self.dependencies = defaultdict(dict)
        assignments = []
        for node in parsed.nodes:
            locator = node['locator']
            if locator['nodeKind'] not in ASSIGNMENTS:
                continue
            assignments.append(node)
        continuous = sorted((n['startByte'], n['endByte']) for n in assignments
                            if n['locator']['nodeKind'] == 'ContinuousAssign')
        # A continuous statement can contain several independent assignments.
        # Only a single-expression statement can safely represent its child.
        from bisect import bisect_right
        starts = [a for a, _ in continuous]
        children, parent = defaultdict(list), {}
        for node in assignments:
            if node['locator']['nodeKind'] != 'AssignmentExpression':
                continue
            a, b = node['startByte'], node['endByte']
            j = bisect_right(starts, a) - 1
            if j >= 0 and b <= continuous[j][1]:
                children[continuous[j]].append((a, b))
                parent[(a, b)] = continuous[j]
        self._continuous_expressions = set(parent)
        ranges = {}
        for node in assignments:
            symbol = node['locator']['symbol']
            a, b = node['startByte'], node['endByte']
            kind = node['locator']['nodeKind']
            if kind == 'ContinuousAssign' and len(children[(a, b)]) > 1:
                continue
            if kind == 'AssignmentExpression' and (a, b) in parent and len(children[parent[(a, b)]]) == 1:
                # Read hints refer to the expression's range, so retain that
                # range for lookup while displaying the enclosing assignment.
                continue
            ranges[(a, b)] = node
            self._add(symbol.rsplit('.', 1)[-1], 'write', node)
        for node in assignments:
            a, b = node['startByte'], node['endByte']
            if (a, b) not in ranges and (a, b) in parent:
                ranges[(a, b)] = ranges.get(parent[(a, b)])
        for mode, entries in (('read', parsed.assignment_reads), ('control', parsed.assignment_controls)):
            for symbol, a, b in entries:
                node = ranges.get((a, b))
                if node is not None:
                    self._add(symbol, mode, node)
                    target = node['locator']['symbol']
                    module = target.split('.', 1)[0]
                    target = target.rsplit('.', 1)[-1]
                    key = (symbol, target, mode, node['startByte'], node['endByte'])
                    edge = dict(source=symbol, target=target, kind=mode, artifact=artifact,
                                span=node['span'], scope=module, byteStart=node['startByte'])
                    self.dependencies[(module, 'downstream', symbol)][key] = edge
                    self.dependencies[(module, 'upstream', target)][key] = edge
        # Search in source order without copying every matching candidate for
        # each query. Construction happens once per immutable syntax index.
        self.by_symbol = {key: tuple(sorted(items.items())) for key, items in self.by_symbol.items()}
        # Module-scoped postings reuse the immutable entries. A search in one
        # module need not scan matching identifiers across the entire file.
        by_module = defaultdict(list)
        for (symbol, mode), entries in self.by_symbol.items():
            for entry in entries:
                target = entry[1]['symbol']
                if '.' in target:
                    by_module[(symbol, mode, target.split('.', 1)[0])].append(entry)
        self.by_module = {key: tuple(entries) for key, entries in by_module.items()}
        module_postings = defaultdict(list)
        for (symbol, mode, module), entries in self.by_module.items():
            module_postings[(mode, module)].append((symbol, entries))
        self._module_postings = {key: tuple(value) for key, value in module_postings.items()}
        self._scope_indexes = OrderedDict()
        self._scope_builds = {}
        self._scope_index_weight = 0
        self._search_cache = OrderedDict()
        self._search_lock = Lock()
        self._search_builds = {}
        self._bitmap_lock = Lock()
        self._bitmap_modes = OrderedDict()
        self._bitmap_builds = {}

    def widths_for(self, symbol):
        # Nested scopes can shadow module declarations. Avoid applying a
        # module-level width to a candidate in an unresolved scope.
        parts = symbol.split('.')
        if not self.widths_complete or len(parts) != 2:
            return {parts[-1]: None}
        return self.signal_widths

    def write_candidate(self, symbol, module, start, end):
        """Find an exact indexed write span without scanning all postings."""
        from bisect import bisect_left
        entries = self.by_module.get((symbol, "write", module), ())
        key = (start, end, "write")
        pos = bisect_left(entries, key, key=lambda entry: entry[0])
        if pos == len(entries) or entries[pos][0] != key:
            return None
        return entries[pos][1]
    def _bitmap_mode(self, mode, scope=None):
        """Build sparse blocks lazily for exact unions of multi-symbol searches."""
        with self._bitmap_lock:
            cache_key = mode, scope
            if cache_key in self._bitmap_modes:
                self._bitmap_modes.move_to_end(cache_key)
                return self._bitmap_modes[cache_key]
            future = self._bitmap_builds.get(cache_key)
            owner = future is None
            if owner:
                future = self._bitmap_builds[cache_key] = Future()
        if not owner:
            return future.result()
        try:
            result = self._build_bitmap(mode, scope)
        except BaseException as error:
            with self._bitmap_lock:
                self._bitmap_builds.pop(cache_key, None)
                future.set_exception(error)
            raise
        with self._bitmap_lock:
            self._bitmap_modes[cache_key] = result
            self._bitmap_builds.pop(cache_key, None)
            while len(self._bitmap_modes) > 4:
                self._bitmap_modes.popitem(last=False)
            future.set_result(result)
        return result

    def _build_bitmap(self, mode, scope):
        # Build outside the cache lock so independent scopes can progress.
        entries_by_symbol = (self._module_postings.get((mode, scope), ()) if scope else
            tuple((symbol, entries) for (symbol, entry_mode), entries in self.by_symbol.items()
                  if entry_mode == mode))
        # A heap per identifier becomes expensive for generated RTL with
        # thousands of distinct targets. Use the keyed path for that shape.
        if len(entries_by_symbol) > 1024:
            return self._build_bitmap_keyed(entries_by_symbol)
        # Merge source-ordered postings directly into blocks. Avoid retaining
        # a second full key map and ordinal dictionary for large RTL files.
        def stream(symbol, entries):
            return ((key, symbol, item) for key, item in entries)
        rows = merge(*(stream(symbol, entries) for symbol, entries in entries_by_symbol),
                     key=lambda row: row[0])
        ordered = []
        postings, modules = {}, {}
        for _, group in groupby(rows, key=lambda row: row[0]):
            block, bit = divmod(len(ordered), POSTING_BITS)
            for _, symbol, item in group:
                blocks = postings.setdefault(symbol, {})
                blocks[block] = blocks.get(block, 0) | (1 << bit)
            ordered.append(item)
            target = item['symbol']
            if '.' in target:
                module = target.split('.', 1)[0]
                mask = modules.setdefault(module, {})
                mask[block] = mask.get(block, 0) | (1 << bit)
        return ordered, postings, modules

    @staticmethod
    def _build_bitmap_keyed(entries_by_symbol):
        if sum(len(rows) for _, rows in entries_by_symbol) >= KEYED_STREAM_MIN_POSTINGS:
            return RtlCandidateIndex._build_bitmap_stream(entries_by_symbol)
        # For smaller unions the keyed sort avoids heap work per posting.
        items = {key: item for _, entries in entries_by_symbol for key, item in entries}
        keys = sorted(items)
        ordered = [items[key] for key in keys]
        ordinal = {key: i for i, key in enumerate(keys)}
        postings, modules = {}, {}
        for symbol, entries in entries_by_symbol:
            blocks = {}
            for key, item in entries:
                block, bit = divmod(ordinal[key], POSTING_BITS)
                blocks[block] = blocks.get(block, 0) | (1 << bit)
                target = item['symbol']
                if '.' in target:
                    module = target.split('.', 1)[0]
                    mask = modules.setdefault(module, {})
                    mask[block] = mask.get(block, 0) | (1 << bit)
            postings[symbol] = blocks
        return ordered, postings, modules

    @staticmethod
    def _build_bitmap_stream(entries_by_symbol):
        # Merge sorted postings without retaining full key and ordinal maps.
        heap = [(entries[0][0], i, 0) for i, (_, entries) in enumerate(entries_by_symbol) if entries]
        heapify(heap)
        ordered, postings, modules = [], {symbol: {} for symbol, _ in entries_by_symbol}, {}
        previous = None
        while heap:
            key, i, position = heappop(heap)
            symbol, entries = entries_by_symbol[i]
            item = entries[position][1]
            if not ordered or key != previous:
                ordered.append(item)
                previous = key
            else:
                ordered[-1] = item
            block, bit = divmod(len(ordered) - 1, POSTING_BITS)
            blocks = postings.setdefault(symbol, {})
            blocks[block] = blocks.get(block, 0) | (1 << bit)
            target = item['symbol']
            if '.' in target:
                module = target.split('.', 1)[0]
                mask = modules.setdefault(module, {})
                mask[block] = mask.get(block, 0) | (1 << bit)
            position += 1
            if position < len(entries):
                heappush(heap, (entries[position][0], i, position))
        return ordered, postings, modules

    def _select_bitmap(self, symbols, mode, scope, limit):
        ordered, postings, modules = self._bitmap_mode(mode, scope)
        union = {}
        for symbol in symbols:
            for block, bits in postings.get(symbol, {}).items():
                if scope:
                    bits &= modules.get(scope, {}).get(block, 0)
                if bits:
                    union[block] = union.get(block, 0) | bits
        total = sum(bits.bit_count() for bits in union.values())
        selected = []
        for block in sorted(union):
            bits = union[block]
            while bits and len(selected) < limit:
                lowest = bits & -bits
                bit = lowest.bit_length() - 1
                matched = [symbol for symbol in symbols if postings.get(symbol, {}).get(block, 0) & lowest]
                selected.append(dict(ordered[block * POSTING_BITS + bit], matchedSymbols=matched))
                bits ^= lowest
            if len(selected) == limit:
                break
        return selected, total

    def related_conditions(self, symbols, mode, module, limit=20):
        """Rank syntax candidates by distinct condition identifiers read or controlling them."""
        if (mode not in ('read', 'control') or not isinstance(module, str) or not module
                or '.' in module or not isinstance(symbols, (list, tuple)) or not 1 <= len(symbols) <= 32
                or any(not isinstance(s, str) or not s for s in symbols)
                or type(limit) is not int or not 1 <= limit <= 200):
            raise ValueError('Invalid condition search')
        symbols = tuple(sorted(set(symbols)))
        entries = [self.by_module.get((s, mode, module), ()) for s in symbols]
        if sum(map(len, entries)) < BITMAP_MIN_POSTINGS:
            def stream(symbol, rows):
                return ((key, symbol, item) for key, item in rows)
            streams = [stream(symbol, rows) for symbol, rows in zip(symbols, entries)]
            total = 0
            def candidates():
                nonlocal total
                for key, group in groupby(merge(*streams, key=lambda e: e[0]), key=lambda e: e[0]):
                    rows = list(group)
                    total += 1
                    yield (len(rows), -key[0], -key[1], rows)
            best = nlargest(limit, candidates(), key=lambda row: row[:3])
            selected = [dict(rows[0][2], matchedSymbols=[r[1] for r in rows]) for _, _, _, rows in best]
        else:
            ordered, postings, modules = self._bitmap_mode(mode, module)
            mask = modules.get(module, {})
            blocks = {}
            for symbol in symbols:
                for block, bits in postings.get(symbol, {}).items():
                    bits &= mask.get(block, 0)
                    if bits:
                        blocks.setdefault(block, []).append(bits)
            levels_by_block, total = {}, 0
            for block, masks in blocks.items():
                levels = [0] * (len(masks) + 1)
                for n, bits in enumerate(masks, 1):
                    for k in range(n, 1, -1):
                        levels[k] |= levels[k-1] & bits
                    levels[1] |= bits
                levels_by_block[block] = levels
                total += levels[1].bit_count()
            selected = []
            ordered_blocks = sorted(levels_by_block)
            for score in range(len(symbols), 0, -1):
                for block in ordered_blocks:
                    levels = levels_by_block[block]
                    if score >= len(levels):
                        continue
                    bits = levels[score] & ~(levels[score+1] if score+1 < len(levels) else 0)
                    while bits and len(selected) < limit:
                        low = bits & -bits
                        bit = low.bit_length()-1
                        matched = [s for s in symbols if postings.get(s, {}).get(block, 0) & low]
                        selected.append(dict(ordered[block * POSTING_BITS + bit], matchedSymbols=matched))
                        bits ^= low
                    if len(selected) == limit:
                        break
                if len(selected) == limit:
                    break
        return dict(candidates=selected, total=total, truncated=total > limit,
                    symbols=list(symbols), mode=mode, evidence='syntax_identifier_overlap',
                    analysisLevel=self.level, diagnostics=list(self.diagnostics),
                    snapshotId=self.snapshot_id, profileId=self.profile_id)

    def _add(self, symbol, mode, node):
        key = (node['startByte'], node['endByte'], mode)
        kind = node['locator']['nodeKind']
        form = ('continuous_statement' if kind == 'ContinuousAssign' else
                'continuous_expression' if key[:2] in self._continuous_expressions else 'other')
        self.by_symbol[(symbol, mode)][key] = dict(
            artifact=self.artifact, symbol=node['locator']['symbol'],
            mode=mode, kind=kind, assignmentForm=form, span=node['span'],
            byteStart=key[0], byteEnd=key[1])

    def search(self, symbols, mode, *, snapshot_id, profile_id, scope=None, limit=20):
        if (snapshot_id, profile_id) != (self.snapshot_id, self.profile_id):
            raise ValueError('Snapshot or profile changed')
        if mode not in ('write', 'read', 'control') or type(limit) is not int or not 1 <= limit <= 200:
            raise ValueError('Invalid search options')
        if not isinstance(symbols, (list, tuple)) or not 1 <= len(symbols) <= 32 or any(
                not isinstance(s, str) or not s or len(s) > 256 for s in symbols):
            raise ValueError('Invalid symbols')
        if scope is not None and (not isinstance(scope, str) or not scope or len(scope) > 256):
            raise ValueError('Invalid scope')
        started = perf_counter()
        symbols = tuple(sorted(set(symbols)))
        cache_key = symbols, mode, scope, limit
        with self._search_lock:
            cached = self._search_cache.get(cache_key)
            if cached is not None:
                self._search_cache.move_to_end(cache_key)
            else:
                future = self._search_builds.get(cache_key)
                owner = future is None
                if owner:
                    future = self._search_builds[cache_key] = Future()
        if cached is None:
            if owner:
                try:
                    cached = self._select(symbols, mode, scope, limit)
                except BaseException as error:
                    with self._search_lock:
                        self._search_builds.pop(cache_key, None)
                    future.set_exception(error)
                    raise
                with self._search_lock:
                    self._search_cache[cache_key] = cached
                    self._search_cache.move_to_end(cache_key)
                    while len(self._search_cache) > 64:
                        self._search_cache.popitem(last=False)
                    self._search_builds.pop(cache_key, None)
                future.set_result(cached)
            else:
                cached = future.result()
            selected, total = cached
        else:
            selected, total = cached
        candidates = []
        for item in selected:
            # Syntax hints are deliberately partial. No elaborated hierarchy,
            # timing, semantic equivalence or approved dictionary is inferred.
            features = {'terms': dict(value=.5, evidence='Exact syntax identifier; no approved term binding')}
            if scope:
                features['hierarchy'] = dict(value=.5, evidence='Module syntax scope; instance not elaborated')
            if mode in ('read', 'control'):
                features['dependency'] = dict(value=.5, evidence='Syntax read/control hint; connectivity unverified')
            candidates.append(dict(item, span=dict(item['span']), matchedSymbols=list(item['matchedSymbols']), features=features,
                canonicalKey=f"{self.artifact}:{item['byteStart']:020d}:{item['byteEnd']:020d}:{mode}"))
        ordered = rank(candidates)
        for item in ordered:
            del item['features']
        return dict(candidates=ordered, total=total, truncated=total > limit,
                    analysisLevel=self.level, diagnostics=list(self.diagnostics),
                    elapsedMs=(perf_counter()-started)*1000, snapshotId=self.snapshot_id,
                    profileId=self.profile_id, evidence='syntax_only')

    def _nested_entries(self, symbol, mode, scope):
        """Find a nested scope without rescanning every module posting per query."""
        module = scope.split('.', 1)[0]
        key = symbol, mode, module
        with self._search_lock:
            index = self._scope_indexes.get(key)
            if index is not None:
                self._scope_indexes.move_to_end(key)
            else:
                future = self._scope_builds.get(key)
                owner = future is None
                if owner:
                    future = self._scope_builds[key] = Future()
        if index is None:
            if not owner:
                index = future.result()
            else:
                try:
                    entries = self.by_module.get(key, ())
                    index = tuple(sorted(((item['symbol'], position, item) for position, item in entries),
                                         key=lambda row: (row[0], row[1])))
                except BaseException as error:
                    with self._search_lock:
                        self._scope_builds.pop(key, None)
                        future.set_exception(error)
                    raise
                with self._search_lock:
                    # Bound retained postings; large one-off queries still work.
                    if len(index) <= 1_000_000:
                        self._scope_indexes[key] = index
                        self._scope_index_weight += len(index)
                        while len(self._scope_indexes) > 8 or self._scope_index_weight > 1_000_000:
                            _, evicted = self._scope_indexes.popitem(last=False)
                            self._scope_index_weight -= len(evicted)
                    self._scope_builds.pop(key, None)
                    future.set_result(index)
        # The slash immediately follows the dot in lexical order.
        first = bisect_left(index, (scope + '.',))
        last = bisect_left(index, (scope + '/',))
        return sorted(((position, item) for _, position, item in index[first:last]), key=lambda row: row[0])

    def _select(self, symbols, mode, scope, limit):
        if len(symbols) > 1 and (not scope or '.' not in scope):
            entries = (self.by_module.get((symbol, mode, scope), ()) if scope else
                       self.by_symbol.get((symbol, mode), ()) for symbol in symbols)
            # Small unions are cheaper to merge than to index for the first time.
            if sum(map(len, entries)) >= BITMAP_MIN_POSTINGS:
                return self._select_bitmap(symbols, mode, scope, limit)
        def entries_for(symbol):
            if not scope:
                return self.by_symbol.get((symbol, mode), ())
            module = scope.split('.', 1)[0]
            entries = self.by_module.get((symbol, mode, module), ())
            if scope == module:
                return entries
            return self._nested_entries(symbol, mode, scope)

        def postings(symbol):
            for key, item in entries_for(symbol):
                yield key, symbol, item
        selected, total = [], 0
        if len(symbols) == 1 and (not scope or '.' not in scope):
            entries = entries_for(symbols[0])
            total = len(entries)
            selected = [dict(item, matchedSymbols=symbols[:]) for _, item in islice(entries, limit)]
        else:
            streams = [postings(symbol) for symbol in symbols]
            ordered = merge(*streams, key=lambda entry: entry[0])
            for _, group in groupby(ordered, key=lambda entry: entry[0]):
                total += 1
                if total <= limit:
                    entries = list(group)
                    selected.append(dict(entries[0][2], matchedSymbols=[entry[1] for entry in entries]))
        return selected, total

    def trace(self, symbol, direction, module, *, snapshot_id, profile_id, max_depth=8,
              max_nodes=2000, max_edges=5000):
        if (snapshot_id, profile_id) != (self.snapshot_id, self.profile_id):
            raise ValueError('Snapshot or profile changed')
        if (direction not in ('upstream', 'downstream') or not isinstance(symbol, str)
                or not symbol or not isinstance(module, str) or not module
                or any(type(v) is not int or not 1 <= v <= cap for v, cap in
                       ((max_depth, 8), (max_nodes, 2000), (max_edges, 5000)))):
            raise ValueError('Invalid dependency limits')
        queue = deque([(symbol, 0)])
        visited = {symbol}
        edges, frontier, emitted = [], set(), set()
        while queue:
            current, depth = queue.popleft()
            adjacent = self.dependencies.get((module, direction, current), {})
            if depth >= max_depth:
                if any(key not in emitted for key in adjacent):
                    frontier.add(current)
                continue
            for key, edge in adjacent.items():
                if key in emitted:
                    continue
                other = edge['source'] if direction == 'upstream' else edge['target']
                if len(edges) >= max_edges:
                    frontier.add(current)
                    frontier.update(signal for signal, _ in queue)
                    queue.clear()
                    break
                if other not in visited and len(visited) >= max_nodes:
                    frontier.add(current)
                    continue
                emitted.add(key)
                edges.append(dict(edge, depth=depth+1, fromSignal=current, toSignal=other,
                                  revisited=other in visited))
                if other not in visited:
                    visited.add(other)
                    queue.append((other, depth+1))
        return dict(edges=edges, frontier=sorted(frontier), truncated=bool(frontier),
                    visited=len(visited), direction=direction, analysisLevel=self.level,
                    diagnostics=list(self.diagnostics), snapshotId=self.snapshot_id,
                    profileId=self.profile_id, evidence='syntax_only')
