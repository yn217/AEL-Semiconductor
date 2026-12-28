"""PatternDraft editing contract (docs/68 6.2): pure data model, no I/O."""
import copy
import re

import pattern_diff

ID = re.compile(r"^[A-Z][A-Z0-9_-]*$")
PREFIX = {"stimulus": "ST", "expected": "CP"}
TYPED_FIELDS = ("reset", "domain", "sample", "post")


class DraftError(ValueError):
    pass


def new_draft(base, source=None):
    """Draft over a VerificationPattern; expectedRevision is the base revision."""
    if not isinstance(base, dict) or base.get("kind") != "VerificationPattern":
        raise DraftError("base must be a VerificationPattern")
    if type(base.get("revision")) is not int:
        raise DraftError("base revision is missing")
    used = [item["id"] for key in PREFIX for item in base.get(key, [])]
    return dict(kind="PatternDraft", patternId=base["id"], expectedRevision=base["revision"],
                base=copy.deepcopy(base), working=copy.deepcopy(base), issued=sorted(set(used)),
                tbd={}, typedFields={}, reassignments=[], source=source)


def diff(draft):
    return pattern_diff.changes(draft["base"], draft["working"])


def _rows(draft, key):
    if key not in PREFIX:
        raise DraftError("unknown row kind: %r" % (key,))
    return draft["working"].setdefault(key, [])


def issue_id(draft, key):
    """Core-issued ID: never reused (including deleted IDs), independent of row position."""
    prefix = PREFIX[key] + "-"
    numbers = [int(i[len(prefix):]) for i in draft["issued"]
               if i.startswith(prefix) and i[len(prefix):].isdigit()]
    new = "%s%02d" % (prefix, max(numbers, default=0) + 1)
    draft["issued"].append(new)
    return new


def _find(rows, item_id):
    for index, row in enumerate(rows):
        if row["id"] == item_id:
            return index
    raise DraftError("unknown id: %s" % item_id)


def _steps(draft):
    return {s["id"] for s in draft["working"].get("stimulus", [])}


def add_step(draft, event, action, repeat=1, after=None):
    rows = _rows(draft, "stimulus")
    row = dict(id=issue_id(draft, "stimulus"), event=event, repeat=repeat, action=action)
    rows.insert(len(rows) if after is None else _find(rows, after) + 1, row)
    return row["id"]


def add_checkpoint(draft, stimulus_ref, timing, expected=None, observables=(), obligation_refs=(), after=None):
    """expected=None records TBD; the field stays unset instead of holding a placeholder."""
    if stimulus_ref not in _steps(draft):
        raise DraftError("stimulusRef must be an existing step of this pattern")
    rows = _rows(draft, "expected")
    row = dict(id=issue_id(draft, "expected"), stimulusRef=stimulus_ref, timing=timing,
               observables=list(observables), obligationRefs=list(obligation_refs))
    if expected is None:
        draft["tbd"][row["id"]] = ["expected"]
    else:
        row["expected"] = expected
    rows.insert(len(rows) if after is None else _find(rows, after) + 1, row)
    return row["id"]


def set_expected(draft, checkpoint_id, expected):
    rows = _rows(draft, "expected")
    row = rows[_find(rows, checkpoint_id)]
    if expected is None or expected == "":
        row.pop("expected", None)
        draft["tbd"][checkpoint_id] = ["expected"]
    else:
        row["expected"] = expected
        draft["tbd"].pop(checkpoint_id, None)


def set_stimulus_ref(draft, checkpoint_id, stimulus_ref):
    if stimulus_ref not in _steps(draft):
        raise DraftError("stimulusRef must be an existing step of this pattern")
    rows = _rows(draft, "expected")
    rows[_find(rows, checkpoint_id)]["stimulusRef"] = stimulus_ref


def duplicate(draft, key, item_id):
    rows = _rows(draft, key)
    index = _find(rows, item_id)
    row = copy.deepcopy(rows[index])
    row["id"] = issue_id(draft, key)
    rows.insert(index + 1, row)
    if key == "expected" and item_id in draft["tbd"]:
        draft["tbd"][row["id"]] = list(draft["tbd"][item_id])
    return row["id"]


def move(draft, key, item_id, offset):
    """Reorder only; IDs are untouched."""
    rows = _rows(draft, key)
    index = _find(rows, item_id)
    target = index + offset
    if not 0 <= target < len(rows):
        raise DraftError("move is out of range")
    rows.insert(target, rows.pop(index))


def _endpoint_hits(trace, pattern_id, item_id):
    return [side for side in ("from", "to")
            if trace.get(side, {}).get("id") == pattern_id and trace[side].get("fieldId") == item_id]


def references(draft, key, item_id, traces=(), checkpoint_ids=None):
    """List what still points at a step/checkpoint. `traces` are Trace records."""
    pattern_id = draft["patternId"]
    _find(_rows(draft, key), item_id)
    result = dict(checkpoints=[], traces=[], evidence=[])
    if key == "stimulus":
        result["checkpoints"] = [c["id"] for c in draft["working"].get("expected", [])
                                 if c["stimulusRef"] == item_id]
    for trace in traces:
        if trace.get("kind") != "Trace" or not _endpoint_hits(trace, pattern_id, item_id):
            continue
        result["traces"].append(trace["id"])
        if trace.get("relation") == "evidenced_by":
            result["evidence"].append(trace["to"]["id"])
    return result


def delete(draft, key, item_id, traces=(), reassign_to=None):
    """Delete a step/checkpoint, or refuse while references remain.

    With reassign_to (an existing id of the same kind) the references are
    recorded as an explicit reassignment draft. Trace and Evidence records are
    never edited or deleted here.
    """
    refs = references(draft, key, item_id, traces)
    rows = _rows(draft, key)
    pending = refs["checkpoints"] + refs["traces"]
    if pending:
        if reassign_to is None:
            raise DraftError("references remain: " + repr(refs))
        if reassign_to == item_id or reassign_to not in {r["id"] for r in rows}:
            raise DraftError("reassignment target must be another existing %s" % key)
        for cp in draft["working"].get("expected", []):
            if key == "stimulus" and cp["stimulusRef"] == item_id:
                cp["stimulusRef"] = reassign_to
        draft["reassignments"].append(dict(kind=key, fromId=item_id, toId=reassign_to,
                                           checkpoints=refs["checkpoints"], traces=refs["traces"],
                                           evidence=refs["evidence"], evidenceApplied=False))
    del rows[_find(rows, item_id)]
    draft["tbd"].pop(item_id, None)
    return refs


def set_typed_field(draft, name, free_text=None, typed=None):
    """reset/domain/sample/post hold either free text or a typed object, never both."""
    if name not in TYPED_FIELDS:
        raise DraftError("unknown field: %s" % name)
    if free_text is not None and typed is not None:
        raise DraftError("free text and typed value must not be mixed")
    if free_text is not None and not isinstance(free_text, str):
        raise DraftError("free text must be a string")
    if typed is not None and not isinstance(typed, dict):
        raise DraftError("typed value must be an object")
    if free_text is None and typed is None:
        draft["typedFields"].pop(name, None)
        return
    draft["typedFields"][name] = (dict(mode="free", value=free_text) if typed is None
                                  else dict(mode="typed", value=copy.deepcopy(typed)))


def observation_status(draft, checkpoint_id, existing_observables=None, approved_trace_ids=None, traces=()):
    """Observable existence and checker-link approval, reported separately; None-input -> unknown."""
    rows = _rows(draft, "expected")
    cp = rows[_find(rows, checkpoint_id)]
    if existing_observables is None:
        present = "unknown"
    else:
        known = set(existing_observables)
        present = bool(cp.get("observables")) and all(o in known for o in cp["observables"])
    links = [t for t in traces if t.get("relation") == "observed_by"
             and _endpoint_hits(t, draft["patternId"], checkpoint_id)]
    original = next((c for c in draft["base"].get("expected", []) if c["id"] == checkpoint_id), None)
    step_id = cp.get("stimulusRef")
    old_step = next((s for s in draft["base"].get("stimulus", []) if s["id"] == step_id), None)
    new_step = next((s for s in draft["working"].get("stimulus", []) if s["id"] == step_id), None)
    if cp != original or new_step != old_step:
        link = "stale"
    elif approved_trace_ids is None:
        link = "unknown"
    elif not links:
        link = "none"
    else:
        link = "approved" if all(t["id"] in approved_trace_ids for t in links) else "unapproved"
    return dict(observablePresent=present, checkerLink=link)


def check(draft):
    """Inspection result: list of problems; empty means pass. TBD expectation fails."""
    problems = []
    working = draft["working"]
    steps = _steps(draft)
    for cp in working.get("expected", []):
        cid = cp["id"]
        text = cp.get("expected")
        if (cid in draft["tbd"] or not isinstance(text, str)
                or text.strip().casefold() in ("", "tbd", "tbc", "todo", "未定", "未確定")):
            problems.append(dict(id=cid, code="expected-tbd"))
        if cp.get("stimulusRef") not in steps:
            problems.append(dict(id=cid, code="stimulus-ref-missing"))
        if not cp.get("observables"):
            problems.append(dict(id=cid, code="observables-missing"))
    ids = [i["id"] for key in PREFIX for i in working.get(key, [])]
    for dup in sorted({i for i in ids if ids.count(i) > 1}):
        problems.append(dict(id=dup, code="duplicate-id"))
    if not working.get("expected"):
        problems.append(dict(id=draft["patternId"], code="expected-empty"))
    return problems


def check_save(draft, current_revision):
    """Version check before write: stale expectedRevision is a conflict, not an overwrite."""
    if current_revision != draft["expectedRevision"]:
        raise DraftError("revision conflict: expected %r, found %r"
                         % (draft["expectedRevision"], current_revision))
    return check(draft)


def check_review(draft, current_revision, profile_id, obligations, requirements):
    """Check the draft against the current catalogs before a review or handoff."""
    import pattern_drafts
    if type(current_revision) is not int or current_revision != draft["expectedRevision"]:
        raise DraftError("revision conflict")
    if not profile_id or profile_id not in draft["working"].get("profiles", []):
        return [dict(ruleId="PROFILE-001", message="Current profile is unknown or not applicable")]
    if obligations is None or requirements is None:
        return [dict(ruleId="REF-UNKNOWN", message="Reference catalogs are unavailable")]
    projection = dict(pattern=draft["working"], expectedRevision=draft["expectedRevision"])
    problems = pattern_drafts.validate(projection, current_revision, obligations, requirements)
    problems += [dict(ruleId="EXPECTED-TBD", message=p["id"]) for p in check(draft)
                 if p["code"] == "expected-tbd"]
    return problems
