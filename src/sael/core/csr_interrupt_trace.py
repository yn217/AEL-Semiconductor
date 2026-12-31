"""CSR-to-interrupt trace on a small fixture (L08 / #183, docs/37 §8.2 + docs/45 §9.1-9.2, IRQ-D01..D05). CANDIDATE: library only.

One register holds an enable field and a pending field. Mask stage is fixed to 'notify only' (docs/45 IRQ-D01): pending is
set by the HW event even while disabled, and irq = pending & enable. Nothing is inferred: unknown reset, an undefined
SW x HW race, or an unrecognised access type give None (unknown) that propagates to irq. Every finding and trace
row carries the anchorRef/span of the field or role declaration it concerns so it returns to the source text.
"""
import csr_model as csr

FATAL = ("BAD_WIDTH", "BAD_RANGE", "OUT_OF_RANGE", "ROLE_FIELD_MISSING", "ROLE_NOT_ONE_BIT", "MISSING_NAME", "DUPLICATE_NAME", "ROLE_FIELD_ALIAS")
SAME_EDGE_ORDER = {None: None, "hw_set": ("hw", "sw"), "sw_clear": ("sw", "hw")}


class UntraceableFixture(ValueError):
    def __init__(self, findings):
        self.findings = findings
        where = sorted(f["code"] + ("@" + f["anchorRef"] if "anchorRef" in f else "") for f in findings)
        super().__init__("fixture is not traceable: " + ", ".join(where))


def _pick(fields, name):
    return next((f for f in fields if f.get("name") == name), None)


def _rc_read(field, value, clear_at, role, reasons):
    if field.get("access") != "RC":
        return value
    if value is None:
        reasons.append(role + " reset unknown")
        return None
    result = csr.rc_read(value, clear_at)
    if result["status"] == "unknown":
        reasons.append(role + " RC clear timing not specified")
    return result["next"]


def _write_field(width, field, old, write):
    """An unknown old bit may become known after a deterministic write."""
    possibilities = (0, 1) if old is None else (old,)
    results = []
    for value in possibilities:
        word = value << field['lsb']
        results.append(csr.sw_write(width, [field], word, write['data'], write.get('byteEnable'))[0])
    values = {r['next'] for r in results}
    status = 'unknown' if any(r['status'] == 'unknown' for r in results) else results[0]['status']
    return (next(iter(values)) if len(values) == 1 and status != 'unknown' else None), status


def check_setup(width, fields, enable, pending):
    """Structural findings plus role/access mismatches. `enable`/`pending` = {field, expectedAccess, anchorRef?, span?} from the spec."""
    findings = [f for f in csr.check_register(width, fields) if f["code"] != "UNSPECIFIED_BITS"]
    if enable.get("field") is not None and enable.get("field") == pending.get("field"):
        findings.append(dict(code="ROLE_FIELD_ALIAS", field=enable["field"], role="pending"))
    for role, decl in (("enable", enable), ("pending", pending)):
        position = {k: decl[k] for k in ("anchorRef", "span", "rtlAnchorRef", "rtlSpan") if k in decl}
        field = _pick(fields, decl.get("field"))
        if field is None:
            findings.append(dict(code="ROLE_FIELD_MISSING", role=role, field=decl.get("field"), **position))
            continue
        if csr.field_width(field) != 1:
            findings.append(dict(code="ROLE_NOT_ONE_BIT", role=role, **csr._field_label(field)))
        if field.get("access") != decl.get("expectedAccess"):
            findings.append(dict(code="ACCESS_MISMATCH", role=role, expected=decl.get("expectedAccess"),
                                 actual=field.get("access"), **csr._field_label(field)))
    return findings


def trace(width, fields, enable, pending, steps, priority=None):
    """Run steps [{label, hwEvent?:bool, write?:{data, byteEnable?}, read?:{clearAt?}}] from the reset values.
    Per step: pending is set by hwEvent, cleared/changed by the SW write per its access type, enable per its own type.
    A read step affects RC fields only; an RC clear time that is not stated leaves the value unknown. A read step
    is its own step and cannot be combined with a write or hwEvent."""
    if priority not in SAME_EDGE_ORDER:
        raise ValueError("priority must be hw_set, sw_clear or None")
    problems = [f for f in check_setup(width, fields, enable, pending) if f["code"] in FATAL]
    if problems:
        raise UntraceableFixture(problems)
    en_f, pe_f = _pick(fields, enable["field"]), _pick(fields, pending["field"])
    state = {id(f): f["reset"] if type(f.get("reset")) is int else None for f in (en_f, pe_f)}
    rows = []
    for step in steps:
        en, pe = state[id(en_f)], state[id(pe_f)]
        hw = bool(step.get("hwEvent"))
        write, read = step.get("write"), step.get("read")
        if read is not None and (write is not None or hw):
            raise ValueError("a read step cannot also write or raise hwEvent")
        reasons = []
        sw_clear = sw_pe_updated = sw_pe_unknown = False
        next_en, next_pe = en, pe
        if read is not None:
            next_en = _rc_read(en_f, en, read.get("clearAt"), "enable", reasons)
            next_pe = _rc_read(pe_f, pe, read.get("clearAt"), "pending", reasons)
        if write is not None:
            next_en, en_status = _write_field(width, en_f, en, write)
            next_pe, pe_status = _write_field(width, pe_f, pe, write)
            sw_pe_updated = pe_status == "updated"
            sw_pe_unknown = pe_status == "unknown"
            if next_en is None:
                reasons.append("enable reset unknown")
            lanes = csr._lane_mask(width, write.get("byteEnable"))
            sw_clear = pe_f.get("access") == "W1C" and bool(write["data"] & lanes & (1 << pe_f["lsb"]))
        if hw or sw_clear:
            if pe_f.get("access") == "W1C":
                races = [csr.sw_hw_race(old, sw_clear, hw, priority) for old in ((0, 1) if pe is None else (pe,))]
                outcomes = {r['next'] for r in races}
                next_pe = next(iter(outcomes)) if len(outcomes) == 1 else None
                race = next((r for r in races if r['status'] == 'undefined'), None)
                if race:
                    reasons.append("SW clear x HW set: " + race["reason"])
            elif hw and sw_pe_unknown:
                next_pe = None
                reasons.append("pending access unknown")
            elif hw:
                proposals = {"hw": 1}
                if sw_pe_updated:
                    proposals["sw"] = next_pe
                race = csr.concurrent_update(pe, proposals, SAME_EDGE_ORDER[priority])
                next_pe = race["next"]
                if race["status"] == "undefined":
                    reasons.append("SW write x HW set: " + race["reason"])
        state[id(en_f)], state[id(pe_f)] = next_en, next_pe
        irq = 0 if next_en == 0 or next_pe == 0 else None if next_en is None or next_pe is None else next_en & next_pe
        rows.append(dict(label=step.get("label"), enable=next_en, pending=next_pe, irq=irq, reasons=reasons,
                         enableRef=csr._field_label(en_f), pendingRef=csr._field_label(pe_f)))
    return rows


def report(model, candidate):
    """Resolve a read-only candidate's field and role anchors against the current project snapshot."""
    if not isinstance(candidate, dict) or (candidate.get('snapshotId'), candidate.get('profileId')) != (
            model.snapshot_id, model.profile):
        raise ValueError('Candidate snapshot or profile changed')
    def rtl_ref_ok(decl):
        return decl.get('rtlAnchorRef') is None or isinstance(decl.get('rtlAnchorRef'), str)

    if (not isinstance(candidate.get('fields'), list) or not all(isinstance(f, dict) and rtl_ref_ok(f) for f in candidate['fields'])
            or not isinstance(candidate.get('steps'), list) or not all(isinstance(s, dict) for s in candidate['steps'])
            or not all(isinstance(candidate.get(k), dict) and isinstance(candidate[k].get('field'), str)
                       and isinstance(candidate[k].get('expectedAccess'), str)
                       and isinstance(candidate[k].get('anchorRef'), str) and rtl_ref_ok(candidate[k])
                       for k in ('enable', 'pending'))
            or type(candidate.get('width')) is not int):
        raise ValueError('Invalid CSR candidate structure')
    for step in candidate['steps']:
        write, read = step.get('write'), step.get('read')
        if write is not None and (not isinstance(write, dict) or type(write.get('data')) is not int
                or write['data'] < 0 or ('byteEnable' in write and
                    (type(write['byteEnable']) is not int or write['byteEnable'] < 0))):
            raise ValueError('Invalid CSR write')
        if read is not None and (not isinstance(read, dict) or read.get('clearAt') is not None
                                 and not isinstance(read.get('clearAt'), str)):
            raise ValueError('Invalid CSR read')
    sources = {}

    def resolve(ref, kind='spec'):
        anchor = model.records.get(ref, {})
        artifact = model.records.get(anchor.get('artifact'), {})
        if (anchor.get('kind') != 'Anchor' or ref not in model.resolved
                or artifact.get('artifactKind') != kind or ref not in model.anchor_spans):
            raise ValueError('Resolved ' + kind + ' anchor required: ' + str(ref))
        span = model.anchor_spans[ref]
        sources[ref] = dict(artifact=artifact['id'], path=artifact['path'], span=span)
        return span

    def locate(decl):
        located = dict(decl, span=resolve(decl.get('anchorRef')))
        if decl.get('rtlAnchorRef') is not None:
            located['rtlSpan'] = resolve(decl['rtlAnchorRef'], 'rtl')
        return located

    fields = [locate(field) for field in candidate['fields']]
    roles = {key: locate(candidate[key]) for key in ('enable', 'pending')}
    args = candidate['width'], fields, roles['enable'], roles['pending']
    try:
        rows = trace(*args, candidate['steps'], candidate.get('priority'))
    except UntraceableFixture:
        rows = None
    return dict(snapshotId=model.snapshot_id, profileId=model.profile, provenance='candidate',
                findings=check_setup(*args), rows=rows, sources=sources, verified=False)
