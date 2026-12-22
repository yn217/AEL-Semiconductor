"""SEC-006 candidate: IP-specific extraction perspective packs.

Pure data and counting logic; no AI, network or pack-defined code. IP
attribution comes only from a human-confirmed manifest, never from RTL or AI.
Pack questions never fix a design behaviour; results without evidence stay
undetermined candidates.
"""
from hashlib import sha256
import json
from pathlib import Path

PACK_FILE = Path(__file__).resolve().parent / "ip_packs/ip-perspective-packs-v1.json"
COMMON_PACK = "COMMON"
PACK_KEYS = {"packId", "revision", "extends", "applicability", "perspectives", "enabled"}
PERSPECTIVE_KEYS = {"id", "question", "condition", "related", "requiredEvidence", "negativeExamples"}
APPLICABILITY_KEYS = {"ipKinds", "profiles"}
EXPLICIT_CLASSES = {"project_text", "standard"}


def load_packs(path=PACK_FILE):
    data = json.loads(Path(path).read_text("utf8"))
    packs = {}
    for pack in data["packs"]:
        pack = dict(pack)
        for p in pack["perspectives"]:
            p.setdefault("requiredEvidence", ["sourceLocator"])
        packs[pack["packId"]] = pack
    return packs


def validate_packs(packs, perspectives_per_pack=None):
    """Return a list of error strings; empty means the registry is consistent."""
    errors, seen = [], {}
    for pack_id, pack in packs.items():
        extra = set(pack) - PACK_KEYS
        if extra:
            errors.append(f"{pack_id}: unsupported keys {sorted(extra)}")
        if pack.get("packId") != pack_id:
            errors.append(f"{pack_id}: key does not match packId")
        if not isinstance(pack.get("revision"), int) or isinstance(pack.get("revision"), bool) or pack["revision"] < 1:
            errors.append(f"{pack_id}: revision must be a positive integer")
        for dep in pack.get("extends", []):
            if dep != COMMON_PACK and dep not in packs:
                errors.append(f"{pack_id}: unknown dependency {dep}")
        if set(pack.get("applicability", {})) - APPLICABILITY_KEYS or not pack.get("applicability", {}).get("ipKinds"):
            errors.append(f"{pack_id}: applicability needs ipKinds and only {sorted(APPLICABILITY_KEYS)}")
        if perspectives_per_pack is not None and len(pack["perspectives"]) != perspectives_per_pack:
            errors.append(f"{pack_id}: expected {perspectives_per_pack} perspectives")
        for p in pack["perspectives"]:
            pid = p.get("id")
            if set(p) - PERSPECTIVE_KEYS:
                errors.append(f"{pid}: unsupported keys {sorted(set(p) - PERSPECTIVE_KEYS)}")
            if not p.get("question", "").strip():
                errors.append(f"{pid}: empty question")
            if not p.get("requiredEvidence"):
                errors.append(f"{pid}: requiredEvidence is required")
            if pid in seen:
                errors.append(f"{pid}: duplicate id (also in {seen[pid]})")
            seen[pid] = pack_id
    return errors


def question_digest(perspective):
    body = json.dumps([perspective["question"], perspective.get("condition")], ensure_ascii=False, sort_keys=True)
    return sha256(body.encode("utf8")).hexdigest()[:16]


def _enabled(packs):
    return {k: v for k, v in packs.items() if v.get("enabled", True)}


def resolve_perspectives(pack, scope):
    """Split a pack's perspectives for a scope into applicable, undetermined, excluded."""
    applicable, undetermined, excluded = [], [], []
    profiles = set(scope.get("profiles") or [])
    for p in pack["perspectives"]:
        wanted = (p.get("condition") or {}).get("profile")
        if wanted is None or wanted in profiles:
            applicable.append(p)
        elif not profiles:
            undetermined.append(p)
        else:
            excluded.append((p, f"profile {wanted} not declared; scope profiles {sorted(profiles)}"))
    return applicable, undetermined, excluded


def packs_for_scope(scope, packs):
    kinds = set(scope.get("ipKinds") or [])
    return [p for p in _enabled(packs).values() if kinds & set(p["applicability"]["ipKinds"])]


def scope_issues(scopes, packs, document_scope_ids=()):
    """Detect unattributed, unconfirmed, multiply attributed, unsupported and unmanifested scopes."""
    known = {k for p in _enabled(packs).values() for k in p["applicability"]["ipKinds"]}
    issues, listed = [], set()
    for s in scopes:
        listed.add(s["scopeId"])
        kinds = s.get("ipKinds") or []
        if not kinds:
            issues.append({"scopeId": s["scopeId"], "issue": "unattributed"})
        elif s.get("status") != "confirmed":
            issues.append({"scopeId": s["scopeId"], "issue": "unconfirmed"})
        if len(kinds) > 1:
            issues.append({"scopeId": s["scopeId"], "issue": "multi_attribution", "ipKinds": list(kinds)})
        missing = [k for k in kinds if k not in known]
        if missing:
            issues.append({"scopeId": s["scopeId"], "issue": "unsupported_ip", "ipKinds": missing})
    issues += [{"scopeId": d, "issue": "not_in_manifest"} for d in document_scope_ids if d not in listed]
    return issues


def _confirmed(scope):
    return scope.get("status") == "confirmed"


def scope_plan(scope, packs, common_ids):
    """Per-scope perspective rows (not per occurrence); keeps the common perspectives."""
    rows = [{"packId": COMMON_PACK, "revision": 1, "perspectiveId": c, "state": "applicable"} for c in common_ids]
    exclusions = []
    if _confirmed(scope):
        for pack in packs_for_scope(scope, packs):
            applicable, undetermined, excluded = resolve_perspectives(pack, scope)
            for p, state in [(p, "applicable") for p in applicable] + [(p, "undetermined") for p in undetermined]:
                rows.append({"packId": pack["packId"], "revision": pack["revision"], "perspectiveId": p["id"], "state": state})
            exclusions += [{"scopeId": scope["scopeId"], "packId": pack["packId"], "perspectiveId": p["id"],
                            "reason": why, "approval": "pending"} for p, why in excluded]
    return rows, exclusions


def obligation_count(scopes, packs, common_ids):
    """Total obligations without expanding the occurrence x perspective product."""
    total = 0
    for s in scopes:
        rows, _ = scope_plan(s, packs, common_ids)
        total += len(rows) * len(s["occurrences"])
    return total


def requirement_count(scopes):
    """Distinct source occurrences; several perspectives or scopes never double count."""
    return len({o for s in scopes for o in s["occurrences"]})


def iter_obligations(scopes, packs, common_ids):
    for s in scopes:
        rows, _ = scope_plan(s, packs, common_ids)
        for occurrence in s["occurrences"]:
            for r in rows:
                yield (s["scopeId"], occurrence, r["packId"], r["revision"], r["perspectiveId"])


def summarize(scopes, packs, common_ids, results, perspective_filter=None):
    """Per-perspective state counts. The filter narrows rows only, never the denominator."""
    table = {}
    for s in scopes:
        rows, _ = scope_plan(s, packs, common_ids)
        for r in rows:
            cell = table.setdefault((r["packId"], r["revision"], r["perspectiveId"]),
                                    {"total": 0, "states": {}})
            cell["total"] += len(s["occurrences"])
    for key, state in results.items():
        cell = table.get(key[2:])
        if cell is not None:
            cell["states"][state] = cell["states"].get(state, 0) + 1
    out = []
    for (pack_id, revision, pid), cell in sorted(table.items()):
        if perspective_filter and pid not in perspective_filter:
            continue
        recorded = sum(cell["states"].values())
        out.append({"packId": pack_id, "revision": revision, "perspectiveId": pid, "total": cell["total"],
                    "unprocessed": cell["total"] - recorded, **{k: cell["states"].get(k, 0) for k in
                    ("uncertain", "contradiction", "unapproved")}})
    return {"totalObligations": obligation_count(scopes, packs, common_ids), "rows": out}


def classify_result(result):
    """Only a located project/standard statement is explicit; the rest stays a candidate."""
    located = bool(result.get("sourceLocator"))
    if result.get("classification") in EXPLICIT_CLASSES and located and result.get("answer"):
        return "explicit_" + result["classification"]
    return "undetermined_candidate"


def change_preview(old_packs, new_packs, scopes, common_ids, reason):
    """Obligation delta between two registries. Old-revision evidence is kept, never overwritten."""
    def index(packs):
        idx = {}
        for s in scopes:
            for pack in packs_for_scope(s, packs) if _confirmed(s) else []:
                applicable, undetermined, _ = resolve_perspectives(pack, s)
                for p in applicable + undetermined:
                    idx[(s["scopeId"], pack["packId"], p["id"])] = (pack["revision"], question_digest(p), len(s["occurrences"]))
        return idx
    old, new = index(_enabled(old_packs)), index(_enabled(new_packs))
    added = sum(new[k][2] for k in new.keys() - old.keys())
    removed = sum(old[k][2] for k in old.keys() - new.keys())
    reusable = reanalyze = 0
    for k in old.keys() & new.keys():
        if old[k][:2] == new[k][:2]:
            continue
        if old[k][1] == new[k][1]:
            reusable += new[k][2]
        else:
            reanalyze += new[k][2]
    return {"reason": reason, "approval": "pending", "added": added, "removed": removed,
            "revisionOnlyReusable": reusable, "needsReanalysis": reanalyze,
            "oldRevisionsPreserved": True}
