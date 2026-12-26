"""Pure edit commands and save-time checks for verification pattern drafts (docs/68 6.3)."""
import copy
import re

TBD = "TBD"
_PREFIX = {"stimulus": "ST", "expected": "CP"}


class PatternDraftError(ValueError):
    pass


def create_from_case(pattern, revision, case_id, expectation_id, source_refs):
    if not all(isinstance(v, str) and v for v in (case_id, expectation_id)):
        raise PatternDraftError("case and expectation IDs are required")
    if not isinstance(source_refs, list) or not source_refs or not all(isinstance(r, str) and r for r in source_refs):
        raise PatternDraftError("source references are required")
    return dict(patternId=pattern["id"], expectedRevision=revision, pattern=copy.deepcopy(pattern),
                issued=[r["id"] for k in _PREFIX for r in pattern[k]],
                origin=dict(caseId=case_id, expectationId=expectation_id, sourceRefs=list(source_refs)))


def find_by_case(drafts, case_id, expectation_id):
    """Drafts created from the given case and expectation ID; exact match on both."""
    return [d for d in drafts
            if d.get("origin", {}).get("caseId") == case_id
            and d["origin"].get("expectationId") == expectation_id]


def _rows(draft, kind):
    if kind not in _PREFIX:
        raise PatternDraftError("Unknown row kind")
    return draft["pattern"][kind]


def _find(rows, row_id):
    for i, row in enumerate(rows):
        if row["id"] == row_id:
            return i
    raise PatternDraftError("Unknown row: " + str(row_id))


def _issue_id(draft, kind):
    prefix = _PREFIX[kind]
    used = set(draft["issued"])
    nums = [int(m.group(1)) for i in used if (m := re.fullmatch(prefix + r"-(\d+)", i))]
    n = max(nums, default=0) + 1
    while f"{prefix}-{n:02d}" in used:
        n += 1
    result = f"{prefix}-{n:02d}"
    draft["issued"].append(result)
    return result


def references(draft, kind, row_id, external=()):
    """Checkpoints (for a step) plus external (kind, id, targetRowId) Trace/Evidence refs still pointing at the row."""
    _find(_rows(draft, kind), row_id)
    found = []
    if kind == "stimulus":
        found += [("checkpoint", c["id"]) for c in draft["pattern"]["expected"] if c["stimulusRef"] == row_id]
    found += [(k, i) for k, i, target in external if target == row_id]
    return found


def add_row(draft, kind, row, after=None):
    rows = _rows(draft, kind)
    row = dict(row, id=_issue_id(draft, kind))
    if kind == "expected":
        if row.get("stimulusRef") not in {s["id"] for s in draft["pattern"]["stimulus"]}:
            raise PatternDraftError("stimulusRef must be an existing step")
        row.setdefault("expected", TBD)
        row.setdefault("observables", [])
        row.setdefault("obligationRefs", [])
    rows.insert(len(rows) if after is None else _find(rows, after) + 1, row)
    return row["id"]


def duplicate_row(draft, kind, row_id):
    rows = _rows(draft, kind)
    index = _find(rows, row_id)
    copied = copy.deepcopy(rows[index])
    copied["id"] = _issue_id(draft, kind)
    rows.insert(index + 1, copied)
    return copied["id"]


def move_row(draft, kind, row_id, offset):
    if offset not in (-1, 1):
        raise PatternDraftError("offset must be -1 or 1")
    rows = _rows(draft, kind)
    index = _find(rows, row_id)
    target = index + offset
    if not 0 <= target < len(rows):
        raise PatternDraftError("Row is already at the boundary")
    rows[index], rows[target] = rows[target], rows[index]


def delete_row(draft, kind, row_id, external=()):
    rows = _rows(draft, kind)
    index = _find(rows, row_id)
    refs = references(draft, kind, row_id, external)
    if refs:
        raise PatternDraftError("Row is still referenced: " + ", ".join(f"{k}:{i}" for k, i in refs))
    del rows[index]


def related_obligations(draft, row_id, obligations):
    """Obligations of a checkpoint, or of every checkpoint of a step. Missing info stays 'unknown'."""
    pattern = draft["pattern"]
    cps = [c for c in pattern["expected"] if c["id"] == row_id or c["stimulusRef"] == row_id]
    if not cps and row_id not in {s["id"] for s in pattern["stimulus"]}:
        raise PatternDraftError("Unknown row: " + str(row_id))
    out = []
    for cp in cps:
        for oid in cp["obligationRefs"]:
            info = obligations.get(oid)
            out.append(dict(checkpoint=cp["id"], obligation=oid, requirementId=info and info["requirementId"],
                            status="known" if info else "unknown"))
    return out


def validate(draft, current_revision, obligations, requirements):
    """Save-time check. Returns diagnostics; an empty list means savable."""
    diags = []

    def emit(rule, msg):
        diags.append(dict(ruleId=rule, message=msg))

    if draft["expectedRevision"] != current_revision:
        emit("REV-001", "Draft base revision is stale")
    p = draft["pattern"]
    steps = {s["id"] for s in p["stimulus"]}
    if len(steps) != len(p["stimulus"]) or len({c["id"] for c in p["expected"]}) != len(p["expected"]):
        emit("ID-001", "Duplicate row ID")
    covered = set()
    for cp in p["expected"]:
        cid = cp["id"]
        if cp["stimulusRef"] not in steps:
            emit("VP-001", f"{cid}: stimulusRef is not a step of this pattern")
        if not cp["obligationRefs"]:
            emit("VP-001", f"{cid}: no obligation")
        if not cp.get("observables"):
            emit("VP-001", f"{cid}: no observation point")
        if cp.get("expected") in (None, "", TBD):
            emit("VP-001", f"{cid}: expected value is TBD")
        for oid in cp["obligationRefs"]:
            ob = obligations.get(oid)
            if ob is None:
                emit("REF-001", f"{cid}: unknown obligation {oid}")
                continue
            covered.add(ob["requirementId"])
            if ob["profileId"] not in p["profiles"]:
                emit("VP-001", f"{cid}: obligation profile mismatch {oid}")
    for req in p["requirements"]:
        if req not in requirements:
            emit("REF-001", f"unknown requirement {req}")
    if covered != set(p["requirements"]):
        emit("VP-002", "Requirements and referenced obligations differ")
    return diags
