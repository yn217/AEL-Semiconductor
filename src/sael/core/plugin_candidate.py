"""EXT-150-C candidate: validate a fixed isolated-host plugin response and keep it as an unapproved candidate.

Never writes approved links, EvidenceRun or canonical data. Approval is a separate human record."""
import hashlib
import json
import math
import uuid

SEVERITIES = ("info", "warning", "error")
REF_TYPES = ("rtl", "requirement", "verification")
REF_KEYS = ("type", "entityId", "hierarchy")
TOP_REQUIRED = ("pluginId", "pluginVersion", "snapshotId", "capability", "results")
RESULT_REQUIRED = ("resultId", "ruleId", "severity", "message", "references")
RESULT_OPTIONAL = ("evidence",)
HOST_TOOL = {"name": "plugin_host", "version": "EXT-150-B"}


class Rejected(Exception):
    def __init__(self, code, pointer=""):
        super().__init__(f"{code} {pointer}")
        self.code, self.pointer = code, pointer


def _s(v):
    return isinstance(v, str) and bool(v.strip())


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def _invalid_constant(_value):
    raise ValueError("non-finite JSON value")


def _finite_float(text):
    value = float(text)
    if not math.isfinite(value):
        raise ValueError("non-finite JSON number")
    return value


def _well_formed(v):
    if isinstance(v, str):
        try:
            v.encode("utf-8")
        except UnicodeEncodeError:
            return False
        return True
    if isinstance(v, list):
        return all(_well_formed(x) for x in v)
    if isinstance(v, dict):
        return all(_well_formed(k) and _well_formed(x) for k, x in v.items())
    return True


def _check_reference(ref, q):
    if not isinstance(ref, dict) or ref.get("type") not in REF_TYPES or not _s(ref.get("entityId")):
        raise Rejected("INVALID_REFERENCE", q)
    for k in ref:
        if k not in REF_KEYS:
            raise Rejected("UNKNOWN_FIELD", f"{q}/{k}")
    if "hierarchy" in ref and not _s(ref["hierarchy"]):
        raise Rejected("INVALID_TYPE", f"{q}/hierarchy")


def _check_result(r, i):
    p = f"/results/{i}"
    if not isinstance(r, dict):
        raise Rejected("INVALID_TYPE", p)
    for k in RESULT_REQUIRED:
        if k not in r:
            raise Rejected("MISSING_FIELD", f"{p}/{k}")
    for k in r:
        if k not in RESULT_REQUIRED + RESULT_OPTIONAL:
            raise Rejected("UNKNOWN_FIELD", f"{p}/{k}")
    for k in ("resultId", "ruleId", "message"):
        if not _s(r[k]):
            raise Rejected("INVALID_TYPE", f"{p}/{k}")
    if r["severity"] not in SEVERITIES:
        raise Rejected("INVALID_VALUE", f"{p}/severity")
    if not isinstance(r["references"], list):
        raise Rejected("INVALID_TYPE", f"{p}/references")
    for j, ref in enumerate(r["references"]):
        _check_reference(ref, f"{p}/references/{j}")
    if "evidence" in r and not isinstance(r["evidence"], dict):
        raise Rejected("INVALID_TYPE", f"{p}/evidence")


def validate(raw_text, registration, target, capability, entity_index=None):
    """registration: {pluginId, version, capabilities}. target: {snapshotId}.
    entity_index: {type: ids} of the target snapshot; when given, references must exist in it.
    Returns a candidate record or raises Rejected."""
    try:
        raw = raw_text.encode("utf-8") if isinstance(raw_text, str) else raw_text
    except UnicodeEncodeError:
        raise Rejected("INVALID_TEXT", "")
    if not isinstance(raw, bytes):
        raise Rejected("INVALID_TYPE", "")
    try:
        resp = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_object,
                          parse_constant=_invalid_constant, parse_float=_finite_float)
        well_formed = _well_formed(resp)
    except (ValueError, UnicodeDecodeError, RecursionError):
        raise Rejected("INVALID_JSON")
    if not isinstance(resp, dict):
        raise Rejected("INVALID_TYPE", "")
    if not well_formed:
        raise Rejected("INVALID_TEXT", "")
    for k in TOP_REQUIRED:
        if k not in resp:
            raise Rejected("MISSING_FIELD", "/" + k)
    for k in resp:
        if k not in TOP_REQUIRED:
            raise Rejected("UNKNOWN_FIELD", "/" + k)
    for k in ("pluginId", "pluginVersion", "snapshotId", "capability"):
        if not _s(resp[k]):
            raise Rejected("INVALID_TYPE", "/" + k)
    if not isinstance(resp["results"], list):
        raise Rejected("INVALID_TYPE", "/results")
    if resp["pluginId"] != registration["pluginId"]:
        raise Rejected("PLUGIN_MISMATCH", "/pluginId")
    if resp["pluginVersion"] != registration["version"]:
        raise Rejected("VERSION_MISMATCH", "/pluginVersion")
    if resp["snapshotId"] != target["snapshotId"]:
        raise Rejected("SNAPSHOT_MISMATCH", "/snapshotId")
    if resp["capability"] not in registration["capabilities"]:
        raise Rejected("UNDECLARED_CAPABILITY", "/capability")
    if resp["capability"] != capability:
        raise Rejected("CAPABILITY_MISMATCH", "/capability")
    seen = set()
    for i, r in enumerate(resp["results"]):
        _check_result(r, i)
        if r["resultId"] in seen:
            raise Rejected("DUPLICATE_RESULT", f"/results/{i}/resultId")
        seen.add(r["resultId"])
        if entity_index is not None:
            for j, ref in enumerate(r["references"]):
                if ref["entityId"] not in entity_index.get(ref["type"], ()):
                    raise Rejected("UNKNOWN_REFERENCE", f"/results/{i}/references/{j}")
    digest = "sha256-" + hashlib.sha256(raw).hexdigest()
    return {"kind": "plugin-candidate", "state": "candidate", "approval": None,
            "pluginId": resp["pluginId"], "pluginVersion": resp["pluginVersion"],
            "snapshotId": resp["snapshotId"], "capability": resp["capability"],
            "rawDigest": digest, "rawResponse": raw.decode("utf-8"),
            "results": resp["results"]}


def admit(ledger, candidate):
    """ledger: set of idempotency keys already admitted; a repeated submission is rejected."""
    key = (candidate["pluginId"], candidate["snapshotId"], candidate["rawDigest"])
    if key in ledger:
        raise Rejected("DUPLICATE_SUBMISSION")
    ledger.add(key)
    return candidate


def pin_reference_index(snapshot_id, profile_id, entities):
    """Pin a trusted snapshot's typed IDs; the caller supplies the authoritative snapshot."""
    if not _s(snapshot_id) or not _s(profile_id) or not isinstance(entities, dict):
        raise Rejected('INVALID_REFERENCE_INDEX')
    normalized = {}
    for kind, ids in entities.items():
        if kind not in REF_TYPES or not isinstance(ids, (list, tuple, set, frozenset)) or not all(_s(i) for i in ids):
            raise Rejected('INVALID_REFERENCE_INDEX')
        normalized[kind] = sorted(set(ids))
    body = dict(snapshotId=snapshot_id, profileId=profile_id, entities=normalized)
    encoded = json.dumps(body, sort_keys=True, separators=(',', ':')).encode()
    return dict(body, digest='sha256-' + hashlib.sha256(encoded).hexdigest())


def _bound_index(index, target):
    if not isinstance(index, dict) or not isinstance(target, dict):
        raise Rejected('INVALID_REFERENCE_INDEX')
    pinned = pin_reference_index(index.get('snapshotId'), index.get('profileId'), index.get('entities'))
    if (index.get('digest') != pinned['digest'] or target.get('indexDigest') != pinned['digest'] or
            target.get('snapshotId') != pinned['snapshotId'] or target.get('profileId') != pinned['profileId']):
        raise Rejected('REFERENCE_INDEX_MISMATCH')
    return pinned['entities']


def run_fixture_and_record(manifest, trusted_root, capability, target, params=None, *, entity_index, ledger):
    """Run one isolated-host request (plugin_host; trusted fixture root only) and validate the response
    against the target snapshot index. Without an index nothing runs.
    ledger: idempotency keys of admitted candidates; a repeated submission is rejected.
    Never approves, and never writes links, EvidenceRun or canonical data."""
    import plugin_host
    entry = manifest.get("entry") if isinstance(manifest, dict) else None
    config = dict(params or {})
    input_digest = "sha256-" + hashlib.sha256(
        json.dumps({"method": capability, "params": config}, sort_keys=True).encode("utf-8")).hexdigest()
    rec = {"kind": "plugin-candidate-run", "runId": uuid.uuid4().hex,
           "fixture": {"id": manifest.get("id") if isinstance(manifest, dict) else None,
                       "entry": entry, "sha256": manifest.get("digest") if isinstance(manifest, dict) else None},
           "targetVersion": manifest.get("version") if isinstance(manifest, dict) else None,
           "target": dict(target),
           "command": {"runner": "plugin_host.run_plugin", "method": capability, "interpreter": "python -I <fixture entry>"},
           "tool": dict(HOST_TOOL), "inputDigest": input_digest, "config": config,
           "hostStatus": "not_run", "executionState": "Failed",
           "evidenceRef": None, "referenceCheck": "not_performed",
           "candidate": None, "rejection": None,
           "scope": "isolated trusted fixture only; no production or external plugin was run"}
    if entity_index is None:
        rec["outcome"] = "rejected"
        rec["rejection"] = {"code": "REFERENCE_INDEX_MISSING", "pointer": "",
                            "detail": "target snapshot index is required"}
        return rec
    try:
        references = _bound_index(entity_index, target)
    except Rejected as e:
        rec['outcome'] = 'rejected'
        rec['rejection'] = dict(code=e.code, pointer=e.pointer, detail='')
        return rec
    host = plugin_host.run_plugin(manifest, trusted_root, capability, params)
    rec["hostStatus"] = host["status"]
    rec["executionState"] = "Completed" if host["status"] == "ok" else "TimedOut" if host["status"] == "timeout" else "Failed"
    if host["status"] != "ok":
        rec["outcome"] = "host_" + host["status"]
        rec["rejection"] = {"code": "HOST_" + host["status"].upper(), "pointer": "", "detail": host["detail"]}
        return rec
    rec["evidenceRef"] = {"rawDigest": "sha256-" + hashlib.sha256(host["raw"]).hexdigest()}
    rec["referenceCheck"] = "performed"
    registration = {"pluginId": manifest["id"], "version": manifest["version"],
                    "capabilities": manifest["capabilities"]}
    try:
        candidate = validate(host["raw"], registration, target, capability, references)
        admit(ledger, candidate)
        rec["candidate"] = candidate
        rec["outcome"] = "candidate"
    except Rejected as e:
        rec["outcome"] = "rejected"
        rec["rejection"] = {"code": e.code, "pointer": e.pointer, "detail": ""}
    return rec


def approve(candidate, approver, decision="approved"):
    """Separate human decision record; the candidate itself is not modified."""
    if not _s(approver) or decision not in ("approved", "rejected"):
        raise Rejected("INVALID_APPROVAL")
    if candidate.get("state") != "candidate" or candidate.get("approval") is not None:
        raise Rejected("NOT_PENDING_CANDIDATE")
    return {"kind": "plugin-candidate-decision", "rawDigest": candidate["rawDigest"],
            "pluginId": candidate["pluginId"], "snapshotId": candidate["snapshotId"],
            "approver": approver, "decision": decision}
