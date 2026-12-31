"""Memory/SRAM analysis rules (docs/42 §9.2) and the Core-side cycle comparison (docs/42 §9.4: spec vs macro vs RTL).
CANDIDATE contract: docs/42 §9 is an unadopted extension proposal, so this is a library with no schema/OpenAPI type.
The Core decides; the UI must not re-implement these rules.

Nothing is inferred: missing evidence yields "unknown", an unspecified write priority is a diagnostic (never a
guessed winner), and accesses in different clock domains never share an edge. Record shapes are provisional.
"""
from itertools import combinations, combinations_with_replacement

READ_RESULTS = ("old", "new", "no_change", "undefined", "unknown")
MAPPING_ALIASES = {"low_interleave": "low_interleave", "low_bits": "low_interleave",
                   "high_partition": "high_partition", "high_bits": "high_partition"}
MAPPINGS = tuple(MAPPING_ALIASES)
UNKNOWN = "unknown"


def _is_int(v):
    return type(v) is int


def _pos(v):
    return _is_int(v) and v > 0


def check_memory(memory):
    """Structural findings for depth/width/bankCount/mapping."""
    out = []
    for key in ("depth", "width"):
        if not _pos(memory.get(key)):
            out.append(dict(code="BAD_" + key.upper()))
    if "bankCount" not in memory:
        out.append(dict(code="BANK_COUNT_UNSTATED"))
        return out
    banks = memory["bankCount"]
    if not _pos(banks):
        out.append(dict(code="BAD_BANK_COUNT"))
    elif _pos(memory.get("depth")) and memory["depth"] % banks:
        out.append(dict(code="DEPTH_NOT_DIVISIBLE_BY_BANKS"))
    if banks != 1 and memory.get("addressMapping") not in MAPPINGS:
        out.append(dict(code="UNKNOWN_ADDRESS_MAPPING"))
    return out


def check_address(memory, address):
    """status in_range / out_of_range; unknown when depth or address is not a usable integer."""
    if not _pos(memory.get("depth")) or not _is_int(address):
        return dict(status=UNKNOWN)
    return dict(status="in_range" if 0 <= address < memory["depth"] else "out_of_range")


def check_mask(memory, port, mask):
    """Mask must fit width/granularity lanes. Granularity absent -> unknown (no whole-word assumption)."""
    width, gran = memory.get("width"), port.get("writeMaskGranularity")
    if mask == 'full' and _pos(width):
        return dict(status='ok', selection='full_word')
    if not _pos(width) or not _pos(gran) or not _is_int(mask):
        return dict(status=UNKNOWN)
    if width % gran:
        return dict(status="bad_granularity", code="WIDTH_NOT_MULTIPLE_OF_GRANULARITY")
    lanes = width // gran
    if mask < 0 or mask.bit_length() > lanes:
        return dict(status="out_of_range", lanes=lanes)
    return dict(status="ok", lanes=lanes)


def mask_bits(memory, port, mask):
    """Return selected bits. Only an explicit 'full' selects the entire word."""
    if mask == 'full' and _pos(memory.get('width')):
        return (1 << memory["width"]) - 1
    checked = check_mask(memory, port, mask)
    if checked["status"] == UNKNOWN:
        return None
    if checked["status"] != "ok":
        raise ValueError("Mask does not fit the lanes: " + checked["status"])
    gran = port["writeMaskGranularity"]
    bits = 0
    while mask:
        selected = mask & -mask
        lane = selected.bit_length() - 1
        bits |= ((1 << gran) - 1) << (lane * gran)
        mask ^= selected
    return bits


def bank_row(memory, address):
    """Explicit bank/row translation; unknown for an unspecified mapping or out-of-range address."""
    if check_memory(memory) or check_address(memory, address)["status"] != "in_range":
        return dict(status=UNKNOWN)
    banks = memory["bankCount"]
    if banks == 1:
        return dict(status="ok", bank=0, row=address)
    if MAPPING_ALIASES[memory["addressMapping"]] == "low_interleave":
        return dict(status="ok", bank=address % banks, row=address // banks)
    rows = memory["depth"] // banks
    return dict(status="ok", bank=address // rows, row=address % rows)


def classify_pair(memory, a, b, port_a=None, port_b=None):
    """Address relation (same_address / same_bank_diff_address / diff_bank) and, for the same address, mask relation."""
    ta, tb = bank_row(memory, a.get("address")), bank_row(memory, b.get("address"))
    if ta["status"] != "ok" or tb["status"] != "ok":
        return dict(addressRelation=UNKNOWN, maskRelation=UNKNOWN)
    if a["address"] == b["address"]:
        rel = "same_address"
    elif ta["bank"] == tb["bank"]:
        rel = "same_bank_diff_address"
    else:
        rel = "diff_bank"
    ma, mb = a.get("mask"), b.get("mask")
    if rel != "same_address":
        mask = "not_applicable"
    elif not (_is_int(ma) or ma == 'full') or not (_is_int(mb) or mb == 'full'):
        mask = UNKNOWN
    else:
        bits_a, bits_b = mask_bits(memory, port_a or {}, ma), mask_bits(memory, port_b or {}, mb)
        mask = UNKNOWN if bits_a is None or bits_b is None else "overlap" if bits_a & bits_b else "disjoint"
    return dict(addressRelation=rel, maskRelation=mask)


def read_timing(accept_cycle, latency, consume_cycle=None):
    """Accept (request taken), present (data valid at latency) and consume (receiver takes it) are separate points."""
    if not _is_int(accept_cycle) or not _is_int(latency) or latency < 0:
        return dict(acceptCycle=None, presentCycle=None, consumeCycle=None, status=UNKNOWN)
    present = accept_cycle + latency
    if consume_cycle is None:
        return dict(acceptCycle=accept_cycle, presentCycle=present, consumeCycle=None, status=UNKNOWN)
    if not _is_int(consume_cycle) or consume_cycle < present:
        return dict(acceptCycle=accept_cycle, presentCycle=present, consumeCycle=None, status="consume_before_present")
    return dict(acceptCycle=accept_cycle, presentCycle=present, consumeCycle=consume_cycle, status="ok")


def compare_read_timing(memory, accesses, observations, snapshot=None, profile=None, arbitration=None, access_order=None):
    """Compare each read's accept, present and consume points independently.

    Observations carry `readTiming: {port: {acceptCycle, presentCycle,
    consumeCycle}}`. A matching data value does not establish timing.
    """
    ports = {p['id']: p for p in memory['ports']}
    decisions = {d['index']: d['status'] for d in arbitration['requests']} if arbitration else {}
    expected = []
    for index, access in enumerate(accesses):
        if access['op'] != 'read' or decisions.get(index) == 'rejected' or access_order == 'suppress':
            continue
        accept, consume = access.get('acceptCycle'), access.get('consumeCycle')
        latency = ports[access['port']].get('readLatency')
        valid = lambda v: _is_int(v) and v >= 0
        if decisions.get(index) == 'unknown' or access_order == 'unknown':
            timing = dict(acceptCycle=None, presentCycle=None, consumeCycle=None, status='acceptance_unknown')
        else:
            timing = read_timing(accept, latency, consume)
            if valid(accept):
                timing['acceptCycle'] = accept
            if not valid(accept) or not valid(latency):
                timing['presentCycle'] = None
                timing['consumeCycle'] = None
            elif consume is not None and not valid(consume):
                timing['consumeCycle'] = None
                timing['status'] = 'unknown'
        expected.append(dict(port=access['port'], **timing))
    rows = []
    for source, observation in sorted(observations.items()):
        _need(isinstance(observation, dict), 'Each observation must be an object')
        samples = observation.get('readTiming', {})
        _need(isinstance(samples, dict) and all(isinstance(v, dict) for v in samples.values()),
              'Read timing observations must map ports to timing objects')
        stale = (snapshot is not None and observation.get('snapshot') != snapshot) or (
            profile is not None and observation.get('profile') != profile)
        for timing in expected:
            sample = samples.get(timing['port'], {})
            for point in ('acceptCycle', 'presentCycle', 'consumeCycle'):
                target, actual = timing[point], sample.get(point)
                status = ('stale' if stale else 'not_observed' if actual is None else 'unknown' if target is None
                          else 'match' if _is_int(actual) and actual == target else 'mismatch')
                rows.append(dict(source=source, port=timing['port'], point=point, expected=target,
                                 observed=actual, status=status))
    return dict(expected=expected, rows=rows)


def expected_lifecycle_cycle(memory, pre, accesses, lifecycle, previous_output=None, snapshot=None, profile=None,
                             bank_policy=None):
    """Evaluate an explicitly scoped initialization or reset event on a sparse memory.

    Policy rules are constant, image, retain or unknown. Unlisted image words
    remain unknown. Concurrent accesses require an explicit suppress/after order.
    """
    _need(isinstance(lifecycle, dict) and snapshot and profile and
          (lifecycle.get('snapshotId'), lifecycle.get('profileId')) == (snapshot, profile), 'Lifecycle scope mismatch')
    if bank_policy is not None:
        _need(isinstance(bank_policy, dict) and
              (bank_policy.get('snapshotId'), bank_policy.get('profileId')) == (snapshot, profile),
              'Bank policy scope mismatch')
    anchors = lifecycle.get('sourceAnchors')
    _need(isinstance(anchors, list) and anchors and all(isinstance(a, str) and a for a in anchors),
          'Lifecycle policy requires source anchors')
    event = lifecycle.get('event')
    _need(event in ('initialize', 'reset'), 'Unknown lifecycle event')
    rule = lifecycle.get('initial' if event == 'initialize' else 'reset', dict(kind='unknown'))
    _need(isinstance(rule, dict) and rule.get('kind') in ('constant', 'image', 'retain', 'unknown')
          and not (event == 'initialize' and rule['kind'] == 'retain'), 'Invalid lifecycle rule')
    order = lifecycle.get('accessOrder')
    _need(order in (None, 'suppress', 'after'), 'Invalid lifecycle access order')
    accesses = list(accesses)
    expected_cycle(memory, pre, accesses, previous_output, snapshot, profile)  # validate all requests
    width, depth = memory['width'], memory['depth']
    valid_word = lambda v: _is_int(v) and 0 <= v < 1 << width
    _need(isinstance(pre, dict) and all(_is_int(a) and 0 <= a < depth and valid_word(v) for a, v in pre.items()),
          'Invalid pre-state')
    kind = rule['kind']
    image = {}
    if kind == 'constant':
        _need(valid_word(rule.get('value')), 'Invalid constant lifecycle value')
    if kind == 'image':
        words = rule.get('words')
        _need(isinstance(words, dict), 'Lifecycle image must be an address map')
        for address, value in words.items():
            if isinstance(address, str) and address.isascii() and address.isdecimal() and str(int(address)) == address:
                address = int(address)
            _need(_is_int(address) and 0 <= address < depth and valid_word(value) and address not in image,
                  'Invalid lifecycle image word')
            image[address] = value
    addresses = set(pre) | {a['address'] for a in accesses} | set(image)
    if kind == 'retain':
        base = dict(pre)
    elif kind == 'constant':
        base = {a: rule['value'] for a in addresses}
    elif kind == 'image':
        base = dict(image)
    else:
        base = {}
    disposition = (order or 'unknown') if accesses else 'none'
    arbitration = None
    if accesses and order == 'after':
        if bank_policy is None:
            cycle = expected_cycle(memory, base, accesses, previous_output, snapshot, profile)
        else:
            cycle, arbitration = expected_arbitrated_cycle(memory, base, accesses, bank_policy, previous_output, snapshot, profile)
    else:
        cycle = expected_cycle(memory, base, [], previous_output, snapshot, profile)
        if accesses and order is None:
            for access in accesses:
                if access['op'] == 'write':
                    cycle['post'][access['address']] = ('unknown', 'reset/access ordering not stated')
                else:
                    cycle['reads'][access['port']] = ('unknown', 'reset/access ordering not stated')
            cycle['notes'].append(dict(kind='lifecycle_access_order_unknown', anchors=list(anchors)))
    for address in addresses:
        if address not in cycle['post']:
            cycle['post'][address] = ('unknown', 'lifecycle value not stated for this address')
    evidence = dict(event=event, rule=kind, accessOrder=disposition, sourceAnchors=list(anchors),
                    defaultValue=rule['value'] if kind == 'constant' else None,
                    unlistedWords='retained' if kind == 'retain' else 'constant' if kind == 'constant' else 'unknown')
    return cycle, arbitration, evidence


def read_response(read_result, old, new, previous_output):
    """Value the read port shows. no_change keeps the previous output; undefined/unknown yield no value."""
    if read_result not in READ_RESULTS:
        raise ValueError("readResult must be one of %s" % (READ_RESULTS,))
    value = {"old": old, "new": new, "no_change": previous_output}.get(read_result)
    if value is None:
        return dict(status=read_result if read_result in ("undefined", UNKNOWN) else UNKNOWN, value=None)
    return dict(status=read_result, value=value)


def read_result(policy, old, new, previous):
    """Expected read data for a same-address read/write; None when the policy gives no value."""
    return read_response(policy, old, new, previous)["value"]


def check_read(policy, old, new, previous, observed):
    """pass/fail/unknown of observed read data against the policy, with evidence."""
    expected = read_result(policy, old, new, previous)
    evidence = dict(policy=policy, old=old, new=new, previous=previous, expected=expected, observed=observed)
    if expected is None or observed is None:
        return dict(result=UNKNOWN, evidence=evidence)
    return dict(result="pass" if expected == observed else "fail", evidence=evidence)


def evidence_state(run, profile, snapshot):
    """current only when the run was made for the same profile and snapshot; otherwise stale."""
    if run.get("profile") is None or run.get("snapshot") is None:
        return UNKNOWN
    return "current" if run["profile"] == profile and run["snapshot"] == snapshot else "stale"


def memory_update(write_result, old, new):
    """Memory content after the cycle, decided from the write side only (independent of the read response)."""
    if write_result == "written":
        return dict(status="written", value=new)
    if write_result == "not_written":
        return dict(status="not_written", value=old)
    if write_result == "undefined":
        return dict(status="undefined", value=None)
    return dict(status=UNKNOWN, value=None)


def collide(rule, old, new, previous_output):
    """Read response and memory update are separate judgments for one same-address read/write collision."""
    read = read_response(rule.get("readResult"), old, new, previous_output)
    update = memory_update(rule.get("writeResult"), old, new)
    if not rule.get("sourceAnchors"):
        return dict(read=dict(status=UNKNOWN, value=None), update=dict(status=UNKNOWN, value=None))
    return dict(read=read, update=update)


def diagnose_write_write(memory, a, b, priority=None, port_a=None, port_b=None, anchors=None):
    """Duplicate write needs a sourced priority when addresses match and masks overlap; never pick a winner."""
    rel = classify_pair(memory, a, b, port_a, port_b)
    if rel["addressRelation"] == UNKNOWN or (rel["addressRelation"] == "same_address" and rel["maskRelation"] == UNKNOWN):
        return dict(status=UNKNOWN, **rel)
    if rel["addressRelation"] != "same_address" or rel["maskRelation"] == "disjoint":
        return dict(status="no_conflict", **rel)
    if priority in (None, "", UNKNOWN):
        return dict(status="diagnostic", code="MISSING_WRITE_PRIORITY", **rel)
    if not anchors:
        return dict(status=UNKNOWN, code="PRIORITY_UNSOURCED", **rel)
    return dict(status="resolved", priority=priority, **rel)


def check_common_edge(port_a, port_b, common_edge=False):
    """Different clock domains must not be given a common edge; their collision timing is undefined."""
    da, db = port_a.get("domainRef"), port_b.get("domainRef")
    if not _domain_ref(da) or not _domain_ref(db):
        return dict(status=UNKNOWN)
    if da == db:
        return dict(status="same_domain")
    if common_edge:
        return dict(status="violation", code="CROSS_DOMAIN_COMMON_EDGE")
    return dict(status="timing_undefined", code="CROSS_DOMAIN_COLLISION_UNDEFINED")


def _domain_ref(value):
    return isinstance(value, str) and bool(value.strip()) and value != UNKNOWN


SAME, SAME_BANK, OTHER_BANK = 'same_address', 'different_address_same_bank', 'different_bank'


def _need(condition, message):
    if not condition:
        raise ValueError(message)


def _check_memory(memory):
    _need(isinstance(memory, dict), 'Memory must be an object')
    _need(_is_int(memory.get('depth')) and memory['depth'] > 0 and _is_int(memory.get('width')) and memory['width'] > 0,
          'Memory depth and width must be positive integers')
    ports = memory.get('ports')
    _need(isinstance(ports, list) and ports and all(isinstance(p, dict) and isinstance(p.get('id'), str) and p.get('kind') in ('r', 'w', 'rw') for p in ports),
          'Each port needs a string id and kind r/w/rw')
    _need(len({p['id'] for p in ports}) == len(ports), 'Port ids must be unique')
    banks = memory.get('bankCount')
    _need('bankCount' not in memory or (_is_int(banks) and banks > 0 and memory['depth'] % banks == 0), 'bankCount must divide depth')
    mapping = memory.get('addressMapping')
    _need(mapping is None or mapping in MAPPINGS, 'Unknown addressMapping')


def _bank(memory, address):
    if 'bankCount' not in memory:
        return None
    banks = memory['bankCount']
    if banks == 1:
        return 0
    mapping = MAPPING_ALIASES.get(memory.get('addressMapping'))
    if mapping == 'low_interleave':
        return address % banks
    if mapping == 'high_partition':
        return address // (memory['depth'] // banks)
    return None


def address_relation(memory, first, second):
    """Same address / same bank / other bank; unknown when the bank mapping is not stated."""
    _check_memory(memory)
    for a in (first, second):
        _need(_is_int(a) and 0 <= a < memory['depth'], 'Address out of range')
    if first == second:
        return SAME
    b1, b2 = _bank(memory, first), _bank(memory, second)
    if b1 is None or b2 is None:
        return UNKNOWN
    return SAME_BANK if b1 == b2 else OTHER_BANK


def port_combinations(memory):
    """Every unordered port pair with the address relations that can occur; unstated bank mapping stays unknown."""
    _check_memory(memory)
    relations = [SAME]
    if memory['depth'] > 1:
        banks = memory.get('bankCount')
        if banks is None:
            relations.append(UNKNOWN)
        elif banks == 1:
            relations.append(SAME_BANK)
        elif memory.get('addressMapping'):
            # A one-row bank cannot contain two distinct addresses.
            if memory['depth'] // banks > 1:
                relations.append(SAME_BANK)
            relations.append(OTHER_BANK)
        else:
            relations.append(UNKNOWN)
    return [dict(portPair=[a['id'], b['id']], addressRelation=r)
            for a, b in combinations_with_replacement(memory['ports'], 2) if a['id'] != b['id'] or a['kind'] == 'rw'
            for r in relations]


def _rule_for(memory, pair, relation, operations=None, mask_relation=None, snapshot=None, profile=None):
    def matches(r):
        ports = r.get('portPair', [])
        if sorted(ports) != sorted(pair) or r.get('addressRelation') != relation:
            return False
        if 'snapshotId' in r and r['snapshotId'] != snapshot:
            return False
        if 'profiles' in r and profile not in r['profiles']:
            return False
        if operations:
            if 'operationPair' not in r:
                return False
            actual = list(zip(pair, operations))
            if sorted(zip(ports, r['operationPair'])) != sorted(actual):
                return False
        if r.get('timingRelation') not in ('same_cycle', 'same_edge'):
            return False
        if mask_relation and r.get('maskRelation') != mask_relation:
            return False
        return True

    hits = [r for r in memory.get('collisionRules', []) if matches(r)]
    return hits[0] if len(hits) == 1 else None


def _apply_mask(old, new, bits, width):
    full = (1 << width) - 1
    return (old & ~bits & full) | (new & bits & full)


def _collision_domain(group, ports):
    """'same', 'different', or None when an access has no stated clock domain (its port or the access must state one)."""
    domains = [a['domain'] if 'domain' in a else ports[a['port']].get('domainRef') for a in group]
    if not all(_domain_ref(d) for d in domains):
        return None
    return 'different' if len(set(domains)) > 1 else 'same'


def arbitrate_banks(memory, accesses, policy):
    """Evaluate an explicit per-bank simultaneous-access capacity rule.

    Each request consumes one slot. Priority lists ports highest first. The
    caller must bind the policy to its specification scope before use.
    No common edge is assumed for requests from different clock domains.
    """
    _check_memory(memory)
    accesses = list(accesses)
    _need(isinstance(policy, dict) and _is_int(policy.get('capacityPerBank'))
          and policy['capacityPerBank'] > 0, 'Positive bank capacity required')
    anchors = policy.get('sourceAnchors')
    _need(isinstance(anchors, list) and anchors and all(isinstance(a, str) and a for a in anchors),
          'Bank capacity requires source anchors')
    priority = policy.get('priority')
    if priority is not None:
        _need(isinstance(priority, list) and all(isinstance(p, str) for p in priority)
              and len(set(priority)) == len(priority), 'Priority must list distinct ports')
    ports = {p['id']: p for p in memory['ports']}
    _need(priority is None or set(priority) <= set(ports), 'Priority names an unknown port')
    cycles = {a['acceptCycle'] for a in accesses if isinstance(a, dict) and 'acceptCycle' in a
              and _is_int(a['acceptCycle'])}
    _need(len(cycles) <= 1, 'Bank arbitration requires one simultaneous cycle')
    rows, groups = [], {}
    for index, access in enumerate(accesses):
        _need(isinstance(access, dict) and access.get('port') in ports, 'Access needs a known port')
        bank = bank_row(memory, access.get('address'))
        row = dict(index=index, port=access['port'], bank=bank.get('bank'), status='unknown', reason=None)
        rows.append(row)
        if bank['status'] != 'ok':
            row['reason'] = 'bank_mapping_unknown'
        else:
            groups.setdefault(bank['bank'], []).append((row, access))
    for bank, group in groups.items():
        requests = [a for _, a in group]
        ids = [a['port'] for a in requests]
        domain = _collision_domain(requests, ports)
        if len(set(ids)) != len(ids):
            reason = 'duplicate_port_request'
        elif len(group) > 1 and domain != 'same':
            reason = 'cross_domain_timing_undefined' if domain == 'different' else 'clock_domain_unknown'
        elif len(group) <= policy['capacityPerBank']:
            for row, _ in group:
                row['status'] = 'accepted'
            continue
        elif priority is None or not set(ids) <= set(priority):
            reason = 'bank_priority_missing'
        else:
            winners = set(sorted(ids, key=priority.index)[:policy['capacityPerBank']])
            for row, _ in group:
                row['status'] = 'accepted' if row['port'] in winners else 'rejected'
                row['reason'] = 'bank_capacity_priority'
            continue
        for row, _ in group:
            row['reason'] = reason
    return dict(requests=rows, sourceAnchors=list(anchors), capacityPerBank=policy['capacityPerBank'])


def expected_cycle(memory, pre, accesses, previous_output=None, snapshot=None, profile=None):
    """Expected post memory and read responses of one cycle from the spec rules; `unknown` where the spec is silent.

    pre: {address: value}; accesses: [{port, op: read|write, address, data?, mask?, domain?}].
    Rules bound to a snapshotId or profiles apply only when the same snapshot/profile is given.
    """
    _check_memory(memory)
    ports = {p['id']: p for p in memory['ports']}
    width, depth = memory['width'], memory['depth']
    full = (1 << width) - 1
    writes, reads_in = [], []
    for a in accesses:
        _need(a.get('port') in ports and a.get('op') in ('read', 'write'), 'Access needs a known port and op')
        port = ports[a['port']]
        kind = port['kind']
        _need(kind == 'rw' or kind == ('r' if a['op'] == 'read' else 'w'), 'Operation not supported by port')
        declared_domain = port.get('domainRef')
        _need(not _domain_ref(declared_domain) or not _domain_ref(a.get('domain')) or declared_domain == a['domain'],
              'Access domain differs from port')
        _need(_is_int(a.get('address')) and 0 <= a['address'] < depth, 'Address out of range')
        if a['op'] == 'write':
            _need(_is_int(a.get('data')) and 0 <= a['data'] < (1 << width), 'Write data does not fit the width')
            _need(a.get('mask') in (None, 'full') or _is_int(a['mask']), 'Mask must be an integer or full')
            writes.append(dict(a, bits=mask_bits(memory, port, a.get('mask'))))
        else:
            reads_in.append(a)
    post = {addr: ('value', v) for addr, v in pre.items()}
    reads, notes = {}, []
    anchors = list(memory.get('sourceAnchors') or [])
    by_addr = {}
    for w in writes:
        by_addr.setdefault(w['address'], []).append(w)
    for addr, group in by_addr.items():
        current = pre.get(addr)
        if len(group) > 1:
            domain = _collision_domain(group, ports)
            if domain == 'different':
                post[addr] = ('undefined', 'different clock domains collide: timing not defined')
                continue
            if domain is None:
                post[addr] = ('unknown', 'clock domain not stated for colliding writes')
                continue
            if any(g['bits'] is None for g in group):
                post[addr] = ('unknown', 'write mask granularity not stated')
                continue
            pair = [g['port'] for g in group[:2]]
            overlap = any(x['bits'] & y['bits'] for x, y in combinations(group, 2))
            rule = _rule_for(memory, pair, SAME, ['write', 'write'], 'overlap' if overlap else 'disjoint',
                             snapshot, profile) if len(group) == 2 else None
            if not overlap:
                merged, covered = current if current is not None else 0, 0
                for g in group:
                    merged = _apply_mask(merged, g['data'], g['bits'], width)
                    covered |= g['bits']
                post[addr] = ('value', merged) if current is not None or covered == full else ('unknown', 'pre value not given')
            elif len(group) == 2 and rule and rule.get('priority') in pair and rule.get('sourceAnchors'):
                win = next(g for g in group if g['port'] == rule['priority'])
                lose = next(g for g in group if g is not win)
                scope = rule.get('priorityScope') if rule.get('priorityScopeAnchors') else None
                if scope not in ('bit', 'port') and lose['bits'] & ~win['bits']:
                    post[addr] = ('unknown', 'priority scope for partially overlapping masks not stated')
                    notes.append(dict(kind='write_priority_scope_missing', address=addr, ports=sorted(pair),
                                      anchors=list(rule['sourceAnchors'])))
                    continue
                ordered = [lose, win] if scope == 'bit' else [win]
                merged, covered = current if current is not None else 0, 0
                for g in ordered:
                    merged = _apply_mask(merged, g['data'], g['bits'], width)
                    covered |= g['bits']
                post[addr] = ('value', merged) if current is not None or covered == full else ('unknown', 'pre value not given')
            else:
                post[addr] = ('unknown', 'overlapping writes without a sourced priority')
                notes.append(dict(kind='write_priority_missing', address=addr, ports=sorted(g['port'] for g in group), anchors=anchors))
        else:
            w = group[0]
            if w['bits'] is None:
                post[addr] = ('unknown', 'write mask granularity not stated')
            elif current is None:
                post[addr] = ('value', w['data']) if w['bits'] == full else ('unknown', 'pre value not given for a partial write')
            else:
                post[addr] = ('value', _apply_mask(current, w['data'], w['bits'], width))
    written = dict(post)
    # A read/write collision takes effect only as its sourced writeResult says; without one the update is unknown.
    for addr, group in by_addr.items():
        policies, crossed = set(), False
        for r in (r for r in reads_in if r['address'] == addr):
            for w in group:
                domain = _collision_domain([r, w], ports)
                if domain == 'different':
                    crossed = True
                    continue
                rule = _rule_for(memory, [r['port'], w['port']], SAME, ['read', 'write'], 'not_applicable', snapshot, profile)
                sourced = bool(rule and rule.get('sourceAnchors') and 'writeResult' in rule)
                policies.add(rule['writeResult'] if sourced and domain and len(group) == 1 else UNKNOWN)
        if crossed:
            post[addr] = ('undefined', 'different clock domains collide: timing not defined')
        elif len(policies) > 1:
            post[addr] = ('unknown', 'conflicting write-result policies')
        elif policies:
            policy = next(iter(policies))
            if policy == 'not_written':
                post[addr] = ('value', pre[addr]) if addr in pre else ('unknown', 'pre value not given')
            elif policy != 'written':
                post[addr] = ('undefined' if policy == 'undefined' else 'unknown', 'write result: ' + str(policy))
    for r in reads_in:
        addr, key = r['address'], r['port']
        same = by_addr.get(addr)
        if not same:
            reads[key] = ('value', pre[addr]) if addr in pre else ('unknown', 'pre value not given')
            continue
        domain = _collision_domain([r] + same, ports)
        if domain == 'different':
            reads[key] = ('undefined', 'different clock domains collide: timing not defined')
            continue
        if domain is None:
            reads[key] = ('unknown', 'clock domain not stated for the colliding read')
            continue
        if len(same) > 1:
            reads[key] = ('unknown', 'several writes to the same address: read result not stated')
            notes.append(dict(kind='read_result_multiple_writers', address=addr, ports=sorted(g['port'] for g in same), anchors=anchors))
            continue
        rule = _rule_for(memory, [r['port'], same[0]['port']], SAME, ['read', 'write'], 'not_applicable', snapshot, profile)
        result = rule.get('readResult') if rule and rule.get('sourceAnchors') else None
        if result == 'old':
            reads[key] = ('value', pre[addr]) if addr in pre else ('unknown', 'pre value not given')
        elif result == 'new':
            reads[key] = written[addr] if written[addr][0] == 'value' else ('unknown', 'written value is not known')
        elif result == 'no_change':
            reads[key] = ('value', previous_output) if previous_output is not None else ('unknown', 'previous output not given')
        elif result == 'undefined':
            reads[key] = ('undefined', 'spec states the result is undefined')
        else:
            reads[key] = ('unknown', 'same-address read result is not stated for this port pair')
            notes.append(dict(kind='read_result_missing', address=addr, ports=[r['port'], same[0]['port']], anchors=anchors))
    return dict(post=post, reads=reads, notes=notes)


def expected_arbitrated_cycle(memory, pre, accesses, policy, previous_output=None, snapshot=None, profile=None):
    """Apply a scoped bank policy before evaluating accepted memory operations."""
    _need(isinstance(policy, dict) and snapshot and profile and
          (policy.get('snapshotId'), policy.get('profileId')) == (snapshot, profile), 'Bank policy scope mismatch')
    accesses = list(accesses)
    # Validate every proposed request, including ones arbitration may reject.
    expected_cycle(memory, pre, accesses, previous_output, snapshot, profile)
    arbitration = arbitrate_banks(memory, accesses, policy)
    decisions = arbitration['requests']
    accepted = [accesses[d['index']] for d in decisions if d['status'] == 'accepted']
    cycle = expected_cycle(memory, pre, accepted, previous_output, snapshot, profile)
    uncertain = [accesses[d['index']] for d in decisions if d['status'] == 'unknown']
    write_addresses = {a['address'] for a in accesses if a['op'] == 'write'}
    for address in {a['address'] for a in uncertain} & write_addresses:
        cycle['post'][address] = ('unknown', 'bank arbitration not determined')
    for access in uncertain:
        if access['op'] == 'read':
            cycle['reads'][access['port']] = ('unknown', 'bank arbitration not determined')
    if uncertain:
        cycle['notes'].append(dict(kind='bank_arbitration_unknown', ports=sorted({a['port'] for a in uncertain}),
                                   anchors=arbitration['sourceAnchors']))
    return cycle, arbitration


def _judge(expected, observed, width=None):
    if observed is None:
        return 'not_observed'
    if type(observed) is not int or (type(width) is int and not 0 <= observed < (1 << width)):
        return 'invalid_observation'
    if expected is None or expected[0] == 'unknown':
        return 'unknown'
    if expected[0] == 'undefined':
        return 'undefined_by_spec'
    return 'match' if observed == expected[1] else 'mismatch'


def compare_views(memory, cycle, observations, snapshot=None, profile=None):
    """Judge the spec expectation against named observations (e.g. macro, rtl). Evidence from another snapshot/profile is stale."""
    _need(isinstance(observations, dict), 'Observations must be an object')
    rows = []
    for source, obs in sorted(observations.items()):
        _need(isinstance(obs, dict), 'Each observation must be an object')
        stale = (snapshot is not None and obs.get('snapshot') != snapshot) or (profile is not None and obs.get('profile') != profile)
        for kind, expected in (('read', cycle['reads']), ('memory', cycle['post'])):
            observed = obs.get('reads' if kind == 'read' else 'post', {})
            _need(isinstance(observed, dict), 'Observation values must be objects')
            for key in sorted(expected, key=str):
                # JSON object keys are strings, including numeric memory addresses.
                if kind == 'memory' and type(key) is int and str(key) in observed:
                    _need(key not in observed or observed[key] == observed[str(key)], 'Conflicting address keys')
                    value = observed[str(key)]
                else:
                    value = observed.get(key)
                rows.append(dict(source=source, kind=kind, key=key, expected=expected[key], observed=value,
                                 status='stale' if stale else _judge(expected[key], value, memory.get('width'))))
    return dict(rows=rows, notes=cycle['notes'], snapshot=snapshot, profile=profile)


def _expectation(pair):
    return dict(state=pair[0], value=pair[1] if pair[0] == 'value' else None,
                reason=pair[1] if pair[0] != 'value' else None)


def evaluate_memory_sequence(memory, initial, cycles, *, snapshot, profile, touched_only=False):
    """Yield sparse specification predictions across contiguous cycles.

    Unknown writes invalidate prior values. Only a later fully determined write
    can restore knowledge. Observations never become the next expected state.
    """
    _need(bool(snapshot and profile), 'Sequence scope required')
    _need(isinstance(initial, dict) and all(_is_int(a) and 0 <= a < memory['depth']
          and _is_int(v) and 0 <= v < (1 << memory['width']) for a, v in initial.items()), 'Invalid initial state')
    known, unknown = dict(initial), {}
    for index, entry in enumerate(cycles):
        _need(isinstance(entry, dict) and _is_int(entry.get('cycle')) and entry['cycle'] == index,
              'Cycles must be contiguous from zero')
        accesses = entry.get('accesses')
        _need(isinstance(accesses, list), 'Cycle accesses must be a list')
        if touched_only:
            addresses = {a.get('address') for a in accesses if isinstance(a, dict)}
            for observation in entry.get('observations', {}).values():
                for address in observation.get('post', {}):
                    if isinstance(address, str) and address.isascii() and address.isdecimal() and str(int(address)) == address:
                        address = int(address)
                    _need(_is_int(address) and 0 <= address < memory['depth'], 'Invalid observed address')
                    addresses.add(address)
            local = {a: known[a] for a in addresses if a in known}
        else:
            addresses, local = set(unknown), known
        prediction = expected_cycle(memory, local, accesses, entry.get('previousOutput'), snapshot, profile)
        for address in addresses:
            if address in unknown:
                prediction['post'].setdefault(address, unknown[address])
            elif touched_only and address not in prediction['post']:
                prediction['post'][address] = ('unknown', 'pre value not given')
        for address, pair in prediction['post'].items():
            if pair[0] == 'value':
                known[address] = pair[1]
                unknown.pop(address, None)
            else:
                known.pop(address, None)
                unknown[address] = pair
        comparison = compare_views(memory, prediction, entry.get('observations', {}), snapshot, profile)
        yield dict(cycle=index, prediction=prediction, comparison=comparison,
                   snapshot=snapshot, profile=profile, lane='specification_prediction')


def comparison_payload(memory, pre, accesses, observations, snapshot, profile, previous_output=None, verification=None,
                       bank_policy=None, lifecycle=None):
    """Read-API payload for the viewer: port combinations, pre/post memory, read responses and spec/macro/RTL verdicts."""
    accesses = list(accesses)
    arbitration = lifecycle_evidence = None
    if lifecycle is not None:
        cycle, arbitration, lifecycle_evidence = expected_lifecycle_cycle(memory, pre, accesses, lifecycle,
            previous_output, snapshot, profile, bank_policy)
    elif bank_policy is None:
        cycle = expected_cycle(memory, pre, accesses, previous_output, snapshot, profile)
    else:
        cycle, arbitration = expected_arbitrated_cycle(memory, pre, accesses, bank_policy, previous_output, snapshot, profile)
    compared = compare_views(memory, cycle, observations, snapshot, profile)
    access_order = lifecycle_evidence['accessOrder'] if lifecycle_evidence else None
    timing = compare_read_timing(memory, accesses, observations, snapshot, profile, arbitration, access_order)
    from sael.core.hardware_verification_trace import trace_payload
    return dict(
        snapshot=snapshot, profile=profile, bankArbitration=arbitration, lifecycleEvidence=lifecycle_evidence,
        readTiming=timing['expected'], timingRows=timing['rows'],
        verificationTrace=trace_payload(verification, snapshot, profile),
        portCombinations=port_combinations(memory),
        pre=[dict(address=a, value=v) for a, v in sorted(pre.items())],
        post=[dict(address=a, **_expectation(p)) for a, p in sorted(cycle['post'].items())],
        reads=[dict(port=k, **_expectation(p)) for k, p in sorted(cycle['reads'].items(), key=lambda kv: str(kv[0]))],
        rows=[dict(r, expected=_expectation(r['expected'])) for r in compared['rows']],
        notes=cycle['notes'], anchorRefs=list(dict.fromkeys(list(memory.get('sourceAnchors') or []) +
            (arbitration['sourceAnchors'] if arbitration else []) +
            (lifecycle_evidence['sourceAnchors'] if lifecycle_evidence else []))))
