"""CSR-to-interrupt trace on a small fixture (L08 / #183, docs/37 §8.2 + docs/45 §9.1-9.2, IRQ-D01..D05). CANDIDATE: library only.

One register holds an enable field and a pending field. Mask stage is fixed to 'notify only' (docs/45 IRQ-D01): pending is
set by the HW event even while disabled, and irq = pending & enable. Nothing is inferred: unknown reset, an undefined
SW-clear x HW-set race, or an unrecognised access type give None (unknown) that propagates to irq. Every finding and trace
row carries the anchorRef/span of the field it concerns so it returns to the source text.
"""
import csr_model as csr


def _pick(fields, name):
    return next((f for f in fields if f.get("name") == name), None)


def check_setup(width, fields, enable, pending):
    """Structural findings plus role/access mismatches. `enable`/`pending` = {field, expectedAccess} taken from the spec."""
    findings = [f for f in csr.check_register(width, fields) if f["code"] != "UNSPECIFIED_BITS"]
    for role, decl in (("enable", enable), ("pending", pending)):
        field = _pick(fields, decl.get("field"))
        if field is None:
            findings.append(dict(code="ROLE_FIELD_MISSING", role=role, field=decl.get("field")))
            continue
        if csr.field_width(field) != 1:
            findings.append(dict(code="ROLE_NOT_ONE_BIT", role=role, **csr._field_label(field)))
        if field.get("access") != decl.get("expectedAccess"):
            findings.append(dict(code="ACCESS_MISMATCH", role=role, expected=decl.get("expectedAccess"),
                                 actual=field.get("access"), **csr._field_label(field)))
    return findings


def trace(width, fields, enable, pending, steps, priority=None):
    """Run steps [{label, hwEvent?:bool, write?:{data, byteEnable?}}] from the reset values.
    Per step: pending is set by hwEvent, cleared/changed by the SW write per its access type, enable per its own type."""
    fatal = ("BAD_WIDTH", "BAD_RANGE", "OUT_OF_RANGE", "ROLE_FIELD_MISSING", "ROLE_NOT_ONE_BIT", "MISSING_NAME", "DUPLICATE_NAME")
    problems = [f for f in check_setup(width, fields, enable, pending) if f["code"] in fatal]
    if problems:
        raise ValueError("fixture is not traceable: " + ", ".join(sorted({p["code"] for p in problems})))
    en_f, pe_f = _pick(fields, enable["field"]), _pick(fields, pending["field"])
    state = {id(f): f["reset"] if type(f.get("reset")) is int else None for f in (en_f, pe_f)}
    rows = []
    for step in steps:
        en, pe = state[id(en_f)], state[id(pe_f)]
        hw = bool(step.get("hwEvent"))
        write = step.get("write")
        reasons = []
        sw_clear = False
        next_en, next_pe = en, pe
        if write is not None:
            old = ((en or 0) << en_f["lsb"]) | ((pe or 0) << pe_f["lsb"])
            out = {r["name"]: r for r in csr.sw_write(width, [en_f, pe_f], old, write["data"], write.get("byteEnable"))}
            next_en = None if en is None or out[en_f["name"]]["status"] == "unknown" else out[en_f["name"]]["next"]
            next_pe = None if pe is None or out[pe_f["name"]]["status"] == "unknown" else out[pe_f["name"]]["next"]
            if en is None:
                reasons.append("enable reset unknown")
            lanes = csr._lane_mask(width, write.get("byteEnable"))
            sw_clear = pe_f.get("access") == "W1C" and bool(write["data"] & lanes & (1 << pe_f["lsb"]))
        if hw or sw_clear:
            if pe is None:
                next_pe = None
                reasons.append("pending reset unknown")
            elif pe_f.get("access") == "W1C":
                race = csr.sw_hw_race(pe, sw_clear, hw, priority)
                next_pe = race["next"]
                if race["status"] == "undefined":
                    reasons.append("SW clear x HW set: " + race["reason"])
            elif hw:
                next_pe = 1
        state[id(en_f)], state[id(pe_f)] = next_en, next_pe
        irq = None if next_en is None or next_pe is None else next_en & next_pe
        rows.append(dict(label=step.get("label"), enable=next_en, pending=next_pe, irq=irq, reasons=reasons,
                         enableRef=csr._field_label(en_f), pendingRef=csr._field_label(pe_f)))
    return rows


def report(model, candidate):
    """Resolve a read-only candidate's field anchors against the current project snapshot."""
    if not isinstance(candidate, dict) or (candidate.get('snapshotId'), candidate.get('profileId')) != (
            model.snapshot_id, model.profile):
        raise ValueError('Candidate snapshot or profile changed')
    if (not isinstance(candidate.get('fields'), list) or not all(isinstance(f, dict) for f in candidate['fields'])
            or not isinstance(candidate.get('steps'), list) or not all(isinstance(s, dict) for s in candidate['steps'])
            or not all(isinstance(candidate.get(k), dict) and isinstance(candidate[k].get('field'), str)
                       and isinstance(candidate[k].get('expectedAccess'), str) for k in ('enable', 'pending'))
            or type(candidate.get('width')) is not int):
        raise ValueError('Invalid CSR candidate structure')
    for step in candidate['steps']:
        write = step.get('write')
        if write is not None and (not isinstance(write, dict) or type(write.get('data')) is not int
                or write['data'] < 0 or ('byteEnable' in write and
                    (type(write['byteEnable']) is not int or write['byteEnable'] < 0))):
            raise ValueError('Invalid CSR write')
    fields = []
    sources = {}
    for field in candidate['fields']:
        ref = field.get('anchorRef')
        anchor = model.records.get(ref, {})
        artifact = model.records.get(anchor.get('artifact'), {})
        if (anchor.get('kind') != 'Anchor' or ref not in model.resolved
                or artifact.get('artifactKind') != 'spec' or ref not in model.anchor_spans):
            raise ValueError('Resolved specification anchor required: ' + str(ref))
        span = model.anchor_spans[ref]
        fields.append(dict(field, span=span))
        sources[ref] = dict(artifact=artifact['id'], path=artifact['path'], span=span)
    args = candidate['width'], fields, candidate['enable'], candidate['pending']
    return dict(snapshotId=model.snapshot_id, profileId=model.profile, provenance='candidate',
                findings=check_setup(*args), rows=trace(*args, candidate['steps'], candidate.get('priority')),
                sources=sources, verified=False)
