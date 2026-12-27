"""EXT-118 candidate: compare two elaborated profiles of one design (parameters, requirement applicability, evidence).

Works on elaboration.run()/compile_profile() results plus explicit side inputs. It makes no
legality decision, runs no solver and approves nothing; unknowns stay unknown."""
import re

_DECIMAL = re.compile(r"-?(0|[1-9][0-9]*)")
_TRUSTED = ("elaborated",)


def parameter_diagnostics(bindings):
    """bindings: [{instance, parameter, value, type?, local?, override?, widthOf?}]. Nothing is coerced or defaulted."""
    out = []
    for b in bindings:
        ref = dict(instance=b.get("instance"), parameter=b.get("parameter"))
        value = b.get("value")
        if value is None:
            out.append(dict(ref, code="unresolved", reason=b.get("reason") or "value not resolved"))
            continue
        if b.get("local") and b.get("override"):
            out.append(dict(ref, code="localparam_override"))
        if b.get("type") == "int" and not (isinstance(value, str) and _DECIMAL.fullmatch(value)):
            out.append(dict(ref, code="type_mismatch", value=value))
        elif b.get("widthOf") and value == "0":
            out.append(dict(ref, code="zero_width"))
    return out


def _rows(result):
    rows, ambiguous = {}, set()
    for row in result.get("items", []):
        path = row["path"]
        if path in rows or path in ambiguous:
            rows.pop(path, None)
            ambiguous.add(path)
        else:
            rows[path] = row
    return rows, ambiguous


def diff_profiles(left, right):
    """left/right: {profile, result, applicability?}. result is an elaboration result;
    applicability maps requirement id -> 'applies' | 'not_applicable' | 'unknown' (evaluated elsewhere)."""
    changes, unresolved = [], []
    ls, rs = left["result"], right["result"]
    complete = ls.get("status") in _TRUSTED and rs.get("status") in _TRUSTED
    (lrows, lamb), (rrows, ramb) = _rows(ls), _rows(rs)
    ambiguous = lamb | ramb
    for path in sorted(ambiguous):
        unresolved.append(dict(path=path, reason="duplicate instance path; alignment is unknown"))
    for path in sorted((set(lrows) | set(rrows)) - ambiguous):
        a, b = lrows.get(path), rrows.get(path)
        if a and b:
            if a["module"] != b["module"]:
                unresolved.append(dict(path=path, reason="definition differs at same path; alignment is a candidate",
                                       left=a["module"], right=b["module"]))
                continue
            for name in sorted(set(a["parameters"]) | set(b["parameters"])):
                lv, rv = a["parameters"].get(name), b["parameters"].get(name)
                if lv != rv:
                    changes.append(dict(kind="parameter", path=path, parameter=name, left=lv, right=rv))
            lp = {p["name"]: p["type"] for p in a["ports"]}
            rp = {p["name"]: p["type"] for p in b["ports"]}
            for name in sorted(set(lp) | set(rp)):
                if lp.get(name) != rp.get(name):
                    changes.append(dict(kind="port_type", path=path, port=name, left=lp.get(name), right=rp.get(name)))
        else:
            side, other = ("left", rs) if a else ("right", ls)
            present = a or b
            if complete:
                changes.append(dict(kind="instance_removed" if a else "instance_added", path=path,
                                    module=present["module"], only=side))
            else:
                unresolved.append(dict(path=path, reason="other side is %s; absence is not a deletion" % other.get("status"),
                                       only=side))
    if not complete:
        unresolved.append(dict(path=None, reason="elaboration not complete (left=%s, right=%s)"
                               % (ls.get("status"), rs.get("status"))))
    la, ra = left.get("applicability") or {}, right.get("applicability") or {}
    for req in sorted(set(la) | set(ra)):
        lv, rv = la.get(req, "unknown"), ra.get(req, "unknown")
        if lv != rv:
            changes.append(dict(kind="applicability", requirement=req, left=lv, right=rv))
    return dict(leftScope=left["profile"], rightScope=right["profile"], changes=changes, unresolvedRefs=unresolved)


def split_evidence(profile, result, evidence):
    """Current evidence of one profile: only items recorded against this profile and its present configDigest.
    Anything else is returned as stale (kept, never shown as current)."""
    digest = result.get("configDigest")
    current, stale = [], []
    for item in evidence:
        ok = item.get("profile") == profile and digest is not None and item.get("configDigest") == digest
        (current if ok else stale).append(item)
    return dict(profile=profile, current=current, stale=stale)


def reuse_proposals(evidence, target_profile, target_result, obligations):
    """One proposal per (evidence, obligation). Same profile + same digest is a redisplay; an unknown dependency
    identity on either side is 'dependency_unknown'; any other profile is 'unverified' unless a proof or review ref
    and assumption mappings are given for that obligation."""
    out = []
    for item in evidence:
        for ob in obligations:
            ex = (item.get("reuse") or {}).get(ob) or {}
            same = item.get("profile") == target_profile and item.get("configDigest") == target_result.get("configDigest") \
                and target_result.get("configDigest") is not None
            if same:
                status = "same_input_redisplay"
            elif item.get("configDigest") is None or target_result.get("configDigest") is None:
                status = "dependency_unknown"
            else:
                proven = (ex.get("proofRef") or ex.get("reviewRef")) and ex.get("assumptionMappingRefs")
                status = "derived_reviewed" if proven else "unverified"
            out.append(dict(sourceEvidenceRef=item["id"], targetProfileRef=target_profile, obligationRef=ob,
                            status=status, sourceProfile=item.get("profile"),
                            dependencyClosureDigest=ex.get("dependencyClosureDigest")))
    return out
