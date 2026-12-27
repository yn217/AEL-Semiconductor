"""EXT-150-C candidate: validate a fixed isolated-host plugin response and keep it as an unapproved candidate.

Never writes approved links, EvidenceRun or canonical data. Approval is a separate human record."""
import hashlib
import json

SEVERITIES = ("info", "warning", "error")
REF_TYPES = ("rtl", "requirement", "verification")
TOP_REQUIRED = ("pluginId", "pluginVersion", "snapshotId", "capability", "results")
RESULT_REQUIRED = ("resultId", "ruleId", "severity", "message", "references")
RESULT_OPTIONAL = ("evidence",)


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
        q = f"{p}/references/{j}"
        if not isinstance(ref, dict) or ref.get("type") not in REF_TYPES or not _s(ref.get("entityId")):
            raise Rejected("INVALID_REFERENCE", q)
    if "evidence" in r and not isinstance(r["evidence"], dict):
        raise Rejected("INVALID_TYPE", f"{p}/evidence")


def validate(raw_text, registration, target):
    """registration: {pluginId, version, capabilities}. target: {snapshotId}.
    Returns a candidate record or raises Rejected."""
    raw = raw_text.encode("utf-8") if isinstance(raw_text, str) else raw_text
    if not isinstance(raw, bytes):
        raise Rejected("INVALID_TYPE", "")
    try:
        resp = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_object, parse_constant=_invalid_constant)
    except (ValueError, UnicodeDecodeError):
        raise Rejected("INVALID_JSON")
    if not isinstance(resp, dict):
        raise Rejected("INVALID_TYPE", "")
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
    seen = set()
    for i, r in enumerate(resp["results"]):
        _check_result(r, i)
        if r["resultId"] in seen:
            raise Rejected("DUPLICATE_RESULT", f"/results/{i}/resultId")
        seen.add(r["resultId"])
    digest = "sha256-" + hashlib.sha256(raw).hexdigest()
    return {"kind": "plugin-candidate", "state": "candidate", "approval": None,
            "pluginId": resp["pluginId"], "pluginVersion": resp["pluginVersion"],
            "snapshotId": resp["snapshotId"], "capability": resp["capability"],
            "rawDigest": digest, "rawResponse": raw.decode("utf-8"),
            "results": resp["results"]}


def run_fixture_and_record(manifest, trusted_root, capability, target, params=None):
    """Run one isolated-host request (plugin_host; trusted fixture root only) and validate the response.
    Returns a run record: fixture, target version, command, host status and candidate or rejection.
    Never approves, and never writes links, EvidenceRun or canonical data."""
    import plugin_host
    host = plugin_host.run_plugin(manifest, trusted_root, capability, params)
    entry = manifest.get("entry") if isinstance(manifest, dict) else None
    rec = {"kind": "plugin-candidate-run",
           "fixture": {"id": manifest.get("id") if isinstance(manifest, dict) else None,
                       "entry": entry, "sha256": manifest.get("digest") if isinstance(manifest, dict) else None},
           "targetVersion": manifest.get("version") if isinstance(manifest, dict) else None,
           "target": dict(target),
           "command": {"runner": "plugin_host.run_plugin", "method": capability, "interpreter": "python -I <fixture entry>"},
           "hostStatus": host["status"], "candidate": None, "rejection": None,
           "scope": "isolated trusted fixture only; no production or external plugin was run"}
    if host["status"] != "ok":
        rec["outcome"] = "host_" + host["status"]
        rec["rejection"] = {"code": "HOST_" + host["status"].upper(), "pointer": "", "detail": host["detail"]}
        return rec
    registration = {"pluginId": manifest["id"], "version": manifest["version"],
                    "capabilities": manifest["capabilities"]}
    try:
        rec["candidate"] = validate(json.dumps(host["result"], ensure_ascii=False), registration, target)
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
