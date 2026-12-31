"""Deterministic bounded SEC-022 sequence plans. Generated stimuli carry no inferred expectations."""
import math
import hashlib
import json
from itertools import groupby
import re

POSITIONS = ('before', 'same', 'after')
ID = re.compile(r'[A-Za-z0-9_.-]{1,128}\Z')
MODES = ('BASELINE', 'ORDER_PERMUTATION', 'EVENT_INSERTION', 'INTERVAL_BOUNDARY', 'REPETITION',
         'INTERLEAVING', 'STATE_PATH', 'TRANSITION_PAIR', 'BOUNDED_EXHAUSTIVE', 'SYMBOLIC', 'USER_SELECTED')


def event_ids(values, known):
    if not isinstance(values, list) or not 1 <= len(values) <= 128 or any(
            not isinstance(v, str) or v not in known for v in values):
        raise ValueError('unknown event')
    return values


def event(kind, cycle, events, **extra):
    result = dict(kind=kind, clockDomain=events[kind].get('clockDomain'), cycle=cycle,
                  edge=events[kind].get('edge'), phase=events[kind].get('phase'), resource=events[kind].get('resource'),
                  shape=events[kind].get('shape', 'UNKNOWN'), durationCycles=events[kind].get('durationCycles'),
                  value=events[kind].get('value'))
    if events[kind].get('transactionId') is not None:
        result['transactionId'] = events[kind]['transactionId']
    return dict(result, **extra)


def prefix_digests(events, scope):
    """Identify ordered edge prefixes within one pinned plan; simultaneous events share an edge."""
    def encode(value):
        return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=True).encode()

    digest = hashlib.sha256(encode(scope)).digest()
    result = []
    indexed = enumerate(events)
    def edge_key(item):
        index, event = item
        cycle = event.get('cycle')
        domain = event.get('clockDomain')
        return ('local', domain, cycle) if domain and cycle is not None else ('unresolved', index)

    for _, group in groupby(indexed, edge_key):
        # Sequence-local IDs are assigned before temporal sorting. They must not
        # change the identity of an otherwise identical edge prefix.
        edge = sorted(encode({k: v for k, v in event.items() if k not in ('eventId', 'relativeToEventId')}).decode()
                      for _, event in group)
        digest = hashlib.sha256(digest + encode(edge)).digest()
        result.append(digest.hex())
    return result


def boundary_offsets(low, high):
    return sorted({v for v in (0, low - 1, low, low + 1, high - 1, high, high + 1) if v >= 0})


class Plan:
    def __init__(self, events, policy):
        self.events, self.policy = events, policy
        self.mode = policy.get('mode')
        if self.mode not in MODES:
            raise ValueError('unknown sequence mode')
        self.frontier = []
        self.count = 0
        self.paths = None
        self._setup()

    def max_events(self):
        p, mode = self.policy, self.mode
        if mode == 'SYMBOLIC':
            return 0
        if mode == 'EVENT_INSERTION':
            return len(p['events']) + 1
        if mode == 'INTERVAL_BOUNDARY':
            return 2
        if mode == 'REPETITION':
            return p['max']
        if mode == 'INTERLEAVING':
            return sum(len(s['events']) for s in p['transactions'])
        if mode in ('STATE_PATH', 'TRANSITION_PAIR'):
            return self.length if self.count is not None else 0
        if mode == 'BOUNDED_EXHAUSTIVE':
            return p['length'] * max(map(len, p['slots']))
        if mode == 'USER_SELECTED':
            return max(map(len, p['sequences']))
        return len(p['events'])

    def _setup(self):
        p, mode, known = self.policy, self.mode, self.events
        fields = {
            'BASELINE': {'events'}, 'EVENT_INSERTION': {'events', 'insertEvents', 'stageIndices', 'gapCycles'},
            'ORDER_PERMUTATION': {'events'}, 'INTERVAL_BOUNDARY': {'events', 'low', 'high', 'inclusive'},
            'REPETITION': {'event', 'min', 'max'}, 'INTERLEAVING': {'transactions'},
            'STATE_PATH': {'states', 'initialState', 'initialStateStatus', 'initialStateEvidenceRefs', 'transitions', 'length'},
            'TRANSITION_PAIR': {'states', 'initialState', 'initialStateStatus', 'initialStateEvidenceRefs', 'transitions'},
            'BOUNDED_EXHAUSTIVE': {'slots', 'length'}, 'USER_SELECTED': {'sequences'}, 'SYMBOLIC': {'bound'}}
        if set(p) - fields[mode] - {'mode', 'evidenceRefs'}:
            raise ValueError('unsupported sequence policy fields')
        if mode == 'BASELINE':
            event_ids(p.get('events'), known)
            self.count = 1
        elif mode == 'EVENT_INSERTION':
            base = event_ids(p.get('events'), known)
            inserts = event_ids(p.get('insertEvents'), known)
            if len(set(inserts)) != len(inserts) or type(p.get('gapCycles', 1)) is not int or not 1 <= p.get('gapCycles', 1) <= 10**9:
                raise ValueError('invalid insertion policy')
            indices = p.get('stageIndices', list(range(len(base))))
            if not indices or any(type(i) is not int or not 0 <= i < len(base) for i in indices) or len(set(indices)) != len(indices):
                raise ValueError('invalid insertion stages')
            self.indices = indices
            self.count = len(indices) * len(inserts) * 3
        elif mode == 'ORDER_PERMUTATION':
            base = event_ids(p.get('events'), known)
            if len(base) > 12 or len(set(base)) != len(base):
                raise ValueError('permutation bound exceeded')
            self.count = math.factorial(len(base))
        elif mode == 'INTERVAL_BOUNDARY':
            if len(event_ids(p.get('events'), known)) != 2:
                raise ValueError('interval requires two events')
            low, high = p.get('low'), p.get('high')
            if type(low) is not int or type(high) is not int or not 0 <= low <= high <= 10**12:
                raise ValueError('invalid interval')
            if p.get('inclusive') is not None and type(p['inclusive']) is not bool:
                raise ValueError('invalid interval inclusion')
            self.offsets = boundary_offsets(low, high)
            self.count = len(self.offsets)
        elif mode == 'REPETITION':
            event_ids([p.get('event')], known)
            low, high = p.get('min'), p.get('max')
            if type(low) is not int or type(high) is not int or not 1 <= low <= high <= 128:
                raise ValueError('invalid repetition bound')
            self.count = high - low + 1
        elif mode == 'INTERLEAVING':
            streams = p.get('transactions')
            if not isinstance(streams, list) or not 2 <= len(streams) <= 8:
                raise ValueError('invalid transactions')
            if any(not isinstance(s, dict) or set(s) - {'id', 'events', 'resource', 'address', 'bank'} or
                   not isinstance(s.get('id'), str) or not ID.fullmatch(s['id']) or
                   any(s.get(k) is not None and type(s[k]) not in (str, int) for k in ('resource', 'address', 'bank'))
                   for s in streams):
                raise ValueError('invalid transaction context')
            lengths = [len(event_ids(s.get('events'), known)) for s in streams]
            if sum(lengths) > 64 or len({s.get('id') for s in streams}) != len(streams) or any(not s.get('id') for s in streams):
                raise ValueError('invalid transaction bound')
            self.count = math.factorial(sum(lengths)) // math.prod(math.factorial(n) for n in lengths)
        elif mode in ('STATE_PATH', 'TRANSITION_PAIR'):
            states = p.get('states') or []
            if not states or len(states) > 256 or any(not isinstance(s, str) or not ID.fullmatch(s) for s in states) or len(set(states)) != len(states):
                raise ValueError('invalid states')
            if p.get('initialStateStatus', 'ASSUMED') not in ('ASSUMED', 'EXPLICIT', 'UNKNOWN'):
                raise ValueError('invalid initial state status')
            if p.get('initialStateStatus') == 'UNKNOWN' or p.get('initialState') is None:
                self.count = None
                self.frontier = [dict(reason='INITIAL_STATE_UNKNOWN')]
                return
            if p['initialState'] not in states:
                raise ValueError('invalid initial state')
            transitions = p.get('transitions') or []
            length = 2 if mode == 'TRANSITION_PAIR' else p.get('length')
            if type(length) is not int or not 1 <= length <= 32 or len(transitions) > 512:
                raise ValueError('invalid state path bound')
            self.transitions = {}
            if len({t.get('id') for t in transitions}) != len(transitions) or any(
                    not isinstance(t.get('id'), str) or not ID.fullmatch(t['id']) for t in transitions):
                raise ValueError('invalid transition identity')
            for t in transitions:
                if t.get('from') not in states or t.get('to') not in states or t.get('event') not in known:
                    raise ValueError('invalid transition')
                self.transitions.setdefault(t['from'], []).append(t)
            self.length = length
            ways = [{s: 1 for s in states}]
            for _ in range(length):
                ways.append({s: sum(ways[-1][t['to']] for t in self.transitions.get(s, [])) for s in states})
            self.ways = ways
            self.count = ways[length][p['initialState']]
            if not self.count:
                self.frontier = [dict(reason='NO_PATH_IN_DECLARED_TRANSITIONS')]
        elif mode == 'BOUNDED_EXHAUSTIVE':
            slots, length = p.get('slots'), p.get('length')
            if not isinstance(slots, list) or not 1 <= len(slots) <= 64 or type(length) is not int or not 1 <= length <= 128:
                raise ValueError('invalid sequence bound')
            for slot in slots:
                if not isinstance(slot, list) or any(not isinstance(v, str) or v not in known for v in slot) or len(set(slot)) != len(slot):
                    raise ValueError('invalid event slot')
            if len({tuple(slot) for slot in slots}) != len(slots):
                raise ValueError('duplicate event slot')
            if max(map(len, slots)) * length > 256:
                raise ValueError('event count bound exceeded')
            self.count = len(slots) ** length
        elif mode == 'USER_SELECTED':
            rows = p.get('sequences')
            if not isinstance(rows, list) or not 1 <= len(rows) <= 5000:
                raise ValueError('invalid selected sequences')
            for row in rows:
                if len(event_ids(row, known)) > 128:
                    raise ValueError('sequence too long')
            self.count = len(rows)
        else:
            bound = p.get('bound')
            if not isinstance(bound, dict) or any(type(bound.get(k)) is not int or bound[k] < 1 for k in ('cycles', 'events')):
                raise ValueError('symbolic bounds required')
            self.count = None
            self.frontier = [dict(reason='SYMBOLIC_ANALYSIS_REQUIRED', bound=p.get('bound'))]

    def at(self, index):
        if self.count is None or not 0 <= index < self.count:
            raise IndexError('sequence index outside bound')
        p, mode, known = self.policy, self.mode, self.events
        events, details = [], {}
        if mode == 'EVENT_INSERTION':
            pos = POSITIONS[index % 3]
            n = index // 3
            insert = p['insertEvents'][n % len(p['insertEvents'])]
            stage = self.indices[n // len(p['insertEvents'])]
            base = p['events']
            events = [event(k, i if known[k].get('clockDomain') == known[base[0]].get('clockDomain') and
                known[k].get('clockDomain') else None, known) for i, k in enumerate(base)]
            anchor = events[stage]
            same = known[insert].get('clockDomain') and known[insert].get('clockDomain') == anchor['clockDomain']
            gap = p.get('gapCycles', 1)
            if type(gap) is not int or not 1 <= gap <= 10**9:
                raise ValueError('invalid insertion gap')
            cycle = anchor['cycle'] + {'before': -gap, 'same': 0, 'after': gap}[pos] if same and anchor['cycle'] is not None else None
            events.append(event(insert, cycle, known, relativeTo=stage, position=pos,
                                orderingState='LOCAL' if cycle is not None else 'UNKNOWN'))
            details = dict(stageIndex=stage, position=pos, insertEvent=insert)
        elif mode == 'INTERVAL_BOUNDARY':
            a, b = p['events']; offset = self.offsets[index]
            same = known[a].get('clockDomain') and known[a].get('clockDomain') == known[b].get('clockDomain')
            events = [event(a, 0 if known[a].get('clockDomain') else None, known),
                      event(b, offset if same else None, known)]
            boundary = offset in (p['low'], p['high'])
            role = ('boundary_unknown' if p.get('inclusive') is None else 'inside' if p['inclusive'] else 'outside') if boundary else \
                'inside' if p['low'] < offset < p['high'] else 'outside'
            details = dict(offset=offset, intervalRole=role,
                           boundaryInclusive=p.get('inclusive'), crossDomainUnknown=not same, representativeOnly=True)
        elif mode == 'INTERLEAVING':
            streams = p['transactions']; positions = [0] * len(streams)
            remaining = [len(s['events']) for s in streams]
            total_left, completions = sum(remaining), self.count
            while total_left:
                for i, stream in enumerate(streams):
                    if not remaining[i]:
                        continue
                    # Of the remaining multinomial paths, this fraction starts
                    # with stream i. Avoid recomputing factorials at each step.
                    count = completions * remaining[i] // total_left
                    if index >= count:
                        index -= count
                        continue
                    k = stream['events'][positions[i]]; positions[i] += 1
                    remaining[i] -= 1; total_left -= 1; completions = count
                    context = {key: stream[key] for key in ('resource', 'address', 'bank') if key in stream}
                    events.append(event(k, None, known, transactionId=stream['id'], **context))
                    break
            details = dict(orderBasis='LOGICAL_INTERLEAVING', transactions=[
                {k: s[k] for k in ('id', 'resource', 'address', 'bank') if k in s} for s in streams])
        elif mode in ('STATE_PATH', 'TRANSITION_PAIR'):
            state = p['initialState']; path = [state]
            for depth in range(self.length, 0, -1):
                for t in self.transitions.get(state, []):
                    count = self.ways[depth - 1][t['to']]
                    if index >= count:
                        index -= count
                        continue
                    events.append(event(t['event'], None, known, transitionId=t['id'], guard=t.get('guard')))
                    state = t['to']; path.append(state); break
            details = dict(states=path, initialState=p['initialState'], initialStateStatus=p.get('initialStateStatus', 'ASSUMED'),
                           pathFeasibility='UNTESTED')
        elif mode == 'BOUNDED_EXHAUSTIVE':
            slots = p['slots']; digits = []
            for _ in range(p['length']):
                index, digit = divmod(index, len(slots)); digits.append(digit)
            domains = {known[k].get('clockDomain') for slot in slots for k in slot}
            local = len(domains) == 1 and None not in domains
            for cycle, digit in enumerate(reversed(digits)):
                events.extend(event(k, cycle if local else None, known, slot=cycle) for k in slots[digit])
        else:
            if mode == 'ORDER_PERMUTATION':
                remaining, kinds = list(p['events']), []
                while remaining:
                    size = math.factorial(len(remaining) - 1)
                    digit, index = divmod(index, size); kinds.append(remaining.pop(digit))
            elif mode == 'REPETITION':
                kinds = [p['event']] * (p['min'] + index)
            elif mode == 'USER_SELECTED':
                kinds = p['sequences'][index]
            else:
                kinds = p['events']
            domains = {known[k].get('clockDomain') for k in kinds}
            local = len(domains) == 1 and None not in domains
            events = [event(k, i if local else None, known) for i, k in enumerate(kinds)]
        # IDs identify occurrences within a sequence. Sort only a single known clock
        # domain, where local cycles establish a real temporal order.
        for n, e in enumerate(events):
            e['eventId'] = 'EV-%04d' % (n + 1)
        if mode == 'EVENT_INSERTION':
            events[-1]['relativeToEventId'] = events[details['stageIndex']]['eventId']
            domains = {e.get('clockDomain') for e in events}
            if len(domains) == 1 and None not in domains and all(type(e.get('cycle')) is int for e in events):
                events.sort(key=lambda e: e['cycle'])
        return dict(events=events, details=details, reachability='UNTESTED', reviewState='PENDING')
